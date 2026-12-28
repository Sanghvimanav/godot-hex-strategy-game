"""Reconcile local worker fixtures through the research controller journal."""
from __future__ import annotations

import hashlib
import re
import stat
from datetime import datetime, timedelta, timezone


def attempt_id(experiment, number=1):
    return f"{experiment}:{number}"


def split_attempt(attempt):
    experiment, number = attempt.split(":")
    return experiment, int(number)


def _identifier(value):
    return isinstance(value, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,127}", value)


def _summary(status, experiment_id):
    if experiment_id not in status["experiments"]:
        raise ValueError("Unknown experiment")
    current = status["experiments"][experiment_id]["attempt_id"]
    assigned, results, abandoned = {}, {}, {}
    acknowledged = False
    for event in status["events"]:
        if event["action"] != "recovery" or event["experiment_id"] != experiment_id:
            continue
        data, attempt = event["data"], event["attempt_id"]
        if data["kind"] == "acknowledged_failure":
            acknowledged = True
        elif data["kind"] == "assigned":
            assigned[attempt] = data
        elif data["kind"] in {"progress", "interrupted", "returned"}:
            acknowledged = False
            if data["kind"] == "interrupted":
                abandoned[attempt] = assigned[attempt]["worker"]
            elif data["kind"] == "returned":
                abandoned.pop(attempt)
            results.update(data["results"])
    games = next(iter(assigned.values()))["games"] if assigned else []
    return {
        "attempt_id": current,
        "worker": assigned.get(current, {}).get("worker"),
        "abandoned": abandoned,
        "acknowledged_failure": acknowledged,
        "results": results,
        "pending": [game for game in games if game not in results],
    }


def _needs_absence_check(status, attempt):
    """An older interruption cannot certify absence after failed settlement."""
    for event in reversed(status["events"]):
        if event["action"] == "finish" and event["attempt"] == attempt:
            return event["failed"]
        if (event["action"] == "recovery" and event["attempt_id"] == attempt
                and event["data"]["kind"] == "interrupted"):
            return False
    return False


def _validate_receipt(item):
    if (not isinstance(item, dict) or set(item) != {"game_id", "outcome", "sha256"}
            or not isinstance(item["game_id"], str)
            or item["outcome"] not in ("win", "loss", "draw", "unresolved")
            or not isinstance(item["sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", item["sha256"])):
        raise ValueError("Invalid compact game receipt")


def validate_recovery_event(status, experiment_id, attempt_id, data, retry):
    """Guard the journal extension even when a caller bypasses Recovery."""
    if not isinstance(data, dict) or not isinstance(data.get("kind"), str):
        raise ValueError("Invalid recovery event")
    kind = data["kind"]
    if retry is not (kind == "retry"):
        raise ValueError("Invalid retry flag")
    summary = _summary(status, experiment_id)
    plan = status["experiments"][experiment_id]["plan"]
    abandoned = attempt_id in summary["abandoned"]
    if kind == "assigned":
        worker, games = data.get("worker"), data.get("games")
        if status["mode"] != "running" or summary["worker"] is not None:
            raise ValueError("Worker assignment blocked")
        if (plan["pool"] not in ("development", "validation") or not _identifier(worker)
                or not isinstance(games, list) or not games
                or not all(map(_identifier, games)) or len(set(games)) != len(games)):
            raise ValueError("Invalid worker, game list or pool")
        if not summary["pending"] and len(games) != plan["budget"]["games"]:
            raise ValueError("First assignment must identify every planned game")
        if summary["pending"] and games != summary["pending"]:
            raise ValueError("Retry only pending games")
    elif kind in {"progress", "interrupted", "returned"}:
        results = data.get("results")
        if not summary["worker"] or not isinstance(results, dict):
            raise ValueError("Expected worker assignment and results")
        pending = set(summary["pending"])
        for game, receipt in results.items():
            _validate_receipt(receipt)
            if game != receipt["game_id"] or game not in pending:
                raise ValueError("Unexpected game result")
            pending.remove(game)
        if kind == "interrupted" and (not pending or (abandoned and not _needs_absence_check(status, attempt_id))):
            raise ValueError("No active pending work")
        if kind == "returned" and not abandoned:
            raise ValueError("Worker was not missing")
    elif kind == "acknowledged_failure":
        # Only an absent, failed, fully charged no-retry attempt can be retired.
        # Keep its outstanding IDs in the history and protect all its receipts.
        events = [e for e in status["events"] if e.get("attempt") == attempt_id]
        reserved = next((e for e in events if e["action"] == "reserve"), {})
        settled = next((e for e in events if e["action"] == "finish"), {})
        if (not abandoned or not summary["pending"] or summary["acknowledged_failure"]
                or data.get("pending") != summary["pending"] or plan["allow_retry"]
                or reserved.get("experiment") != experiment_id or not settled.get("failed")
                or _needs_absence_check(status, attempt_id) or settled["games"] < len(summary["results"])):
            raise ValueError("Require a reconciled failed attempt and exact missing IDs")
    elif kind == "retry":
        if not abandoned or not summary["pending"]:
            raise ValueError("No interrupted work")
    elif kind in {"artifact", "released", "expired"}:
        digest = data.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Expected SHA-256 digest")
        artifacts, expired, released = _inventory(status, experiment_id)
        if kind == "artifact":
            if data.get("class") not in ("trace", "important", "retained_checkpoint"):
                raise ValueError("Unknown retention class")
            if (attempt_id, digest) in artifacts:
                raise ValueError("Artifact already classified")
        else:
            source = data.get("source")
            key = (source, digest)
            if (not isinstance(source, str) or key not in artifacts or key in expired
                    or artifacts[key]["data"]["class"] != "trace" or plan["pool"] != "development"
                    or summary["pending"] or not summary["results"]):
                raise ValueError("Trace protected or outstanding")
            if kind == "released" and data.get("manifest") not in status["experiments"][experiment_id]["evidence"]:
                raise ValueError("Linked evidence manifest required")
            if kind == "expired" and key not in released:
                raise ValueError("Trace not released")
    else:
        raise ValueError("Unknown recovery event")


class Recovery:
    def __init__(self, controller):
        self.controller = controller

    def assign(self, experiment_id, attempt_id, worker, games):
        with self.controller.locked_status() as status:
            status.record_recovery(experiment_id, attempt_id, "Assigned local worker",
                                   {"kind": "assigned", "worker": worker, "games": games})

    def reconcile(self, experiment_id, attempt_id, live_workers, receipts):
        with self.controller.locked_status() as status:
            summary = _summary(status, experiment_id)
            if attempt_id != summary["attempt_id"]:
                return summary
            if not summary["worker"]:
                raise ValueError("No assigned worker")
            if not isinstance(live_workers, set) or not all(map(_identifier, live_workers)):
                raise ValueError("Verified worker inventory required")
            results = {}
            pending = set(summary["pending"])
            for item in receipts:
                _validate_receipt(item)
                game = item["game_id"]
                if game in pending:
                    results[game] = item
                    pending.remove(game)
                elif results.get(game, summary["results"].get(game)) != item:
                    raise ValueError("Unknown or conflicting game")
            missing = summary["worker"] not in live_workers
            abandoned = attempt_id in summary["abandoned"]
            if missing and pending and (not abandoned or _needs_absence_check(status, attempt_id)):
                kind, reason = "interrupted", "Worker absent from inventory"
            elif not missing and abandoned:
                kind, reason = "returned", "Worker present again in inventory"
            else:
                kind, reason = "progress", "Received completed games"
            if kind != "progress" or results:
                data = {"kind": kind, "results": results}
                status.record_recovery(experiment_id, attempt_id, reason, data)
            return _summary(status, experiment_id)

    def acknowledge_failure(self, experiment_id, attempt_id, pending, reason):
        """After verified absence and settlement, permit independent work only."""
        with self.controller.locked_status() as status:
            status.record_recovery(experiment_id, attempt_id, reason,
                                   {"kind": "acknowledged_failure", "pending": pending})

    def retry(self, experiment_id, attempt_id, reason):
        with self.controller.locked_status() as status:
            status.record_recovery(experiment_id, attempt_id, reason, {"kind": "retry"}, retry=True)
            return _summary(status, experiment_id)

    def register(self, experiment_id, attempt_id, digest, kind):
        """Register a local artifact by expected digest, without journaling its contents."""
        if kind not in ("trace", "important", "retained_checkpoint"):
            raise ValueError("Unknown retention class")
        if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Expected SHA-256 digest")
        with self.controller.locked_status() as status:
            artifacts, _, _ = _inventory(status, experiment_id)
            previous = artifacts.get((attempt_id, digest))
            if previous:
                if previous["data"]["class"] != kind:
                    raise ValueError("Conflicting retention class")
                return
            data = {"kind": "artifact", "class": kind, "sha256": digest}
            status.record_recovery(experiment_id, attempt_id, "Registered local artifact", data)

    def release(self, experiment_id, source_attempt, digest, reference):
        """Attest that the named manifest covers this ordinary trace."""
        with self.controller.locked_status() as status:
            summary = _summary(status, experiment_id)
            artifacts, _, released = _inventory(status, experiment_id)
            item = status["experiments"][experiment_id]
            key = (source_attempt, digest)
            if (key not in artifacts or artifacts[key]["data"]["class"] != "trace"
                    or item["plan"]["pool"] != "development" or reference not in item["evidence"]
                    or summary["pending"] or not summary["results"]):
                raise ValueError("Trace protected or outstanding")
            if key not in released:
                data = {"kind": "released", "source": source_attempt, "sha256": digest, "manifest": reference}
                status.record_recovery(experiment_id, summary["attempt_id"], "Trace consolidated", data)

    def expire(self, experiment_id, now=None):
        """Only expire consolidated development traces, never the compact evidence."""
        now = now or datetime.now(timezone.utc)
        with self.controller.locked_status() as status:
            summary = _summary(status, experiment_id)
            artifacts, expired, released = _inventory(status, experiment_id)
            plan = status["experiments"][experiment_id]["plan"]
            report = {}
            for (attempt, digest), event in artifacts.items():
                group = report.setdefault(attempt, {})
                if (attempt, digest) in expired:
                    group[digest] = "expired"
                    continue
                path = self.controller.root / "artifacts" / attempt / digest
                group[digest] = _verify(path, digest)
                if group[digest] != "available":
                    continue
                if (plan["pool"] == "development" and event["data"]["class"] == "trace"
                        and (attempt, digest) in released and summary["results"] and not summary["pending"]
                        and now - datetime.fromisoformat(event["at"]) >= timedelta(days=30)):
                    path.unlink()
                    data = {"kind": "expired", "source": attempt, "sha256": digest}
                    status.record_recovery(experiment_id, summary["attempt_id"], "30 day retention elapsed", data)
                    group[digest] = "expired"
            return report


def _inventory(status, experiment_id):
    artifacts, expired, released = {}, set(), set()
    for event in status["events"]:
        if event.get("experiment_id") != experiment_id:
            continue
        if event["action"] == "recovery":
            data = event["data"]
            if data["kind"] == "artifact":
                artifacts[event["attempt_id"], data["sha256"]] = event
            elif data["kind"] == "expired":
                expired.add((data["source"], data["sha256"]))
            elif data["kind"] == "released":
                released.add((data["source"], data["sha256"]))
    return artifacts, expired, released


def _verify(path, digest):
    try:
        for directory in (path.parent.parent, path.parent):
            if not stat.S_ISDIR(directory.lstat().st_mode):
                return "unsafe"
        if not stat.S_ISREG(path.lstat().st_mode):
            return "unsafe"
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(chunk)
        return "available" if checksum.hexdigest() == digest else "corrupt"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"
