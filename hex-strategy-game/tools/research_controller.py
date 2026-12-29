"""Local research queue. Supervised development execution only."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

import research_meter
from research_recovery import attempt_id, split_attempt, validate_recovery_event
from experiment_records import COMMIT_SHA_PATTERN, validate_record


DAILY_GAMES = 10_000
EXPERIMENT_SECONDS = 3_600


def _pinned_revision(revision):
    return (isinstance(revision, str) and revision.startswith("git:")
            and COMMIT_SHA_PATTERN.fullmatch(revision[4:]))


def _pinned_opponent(identifier):
    if not isinstance(identifier, str):
        return False
    name, _, revision = identifier.partition("@")
    return re.fullmatch("[a-z0-9][a-z0-9_-]*", name) and _pinned_revision(revision)


def _validate_plan(plan):
    if not isinstance(plan, dict):
        raise ValueError("Expected a research plan object")
    try:
        json.dumps(plan, allow_nan=False)
        record = validate_record(plan.get("record"))
    except TypeError as error:
        raise ValueError("Malformed research record") from error
    if record["status"] != "planned" or "backfill" in record or record["measurements"]:
        raise ValueError("Expected a fresh planned Experiment record")
    for field in ("observation", "metric", "success", "failure"):
        if not isinstance(plan.get(field), str) or not plan[field].strip():
            raise ValueError(f"Missing {field}")
    if plan["success"].strip().casefold() == plan["failure"].strip().casefold():
        raise ValueError("Conflicting success and failure criteria")
    frozen = record["frozen_conditions"]
    for revision in (frozen["code_revision"], plan.get("control_revision")):
        if not _pinned_revision(revision):
            raise ValueError("Challenger and control require git:<full SHA>")
    if frozen["execution"]["runner_type"] != "local":
        raise ValueError("Only local plans allowed")
    opponents = plan.get("opponents")
    if (not isinstance(opponents, list) or not opponents
            or not all(map(_pinned_opponent, opponents)) or len(set(opponents)) != len(opponents)):
        raise ValueError("Expected distinct name@git:<full SHA> opponents")
    roles = {"development": "familiar_evaluation", "validation": "unfamiliar_evaluation"}
    pool = plan.get("pool")
    sources = record["data_sources"]
    if (not isinstance(pool, str) or pool not in roles or len(sources) != 1
            or sources[0]["role"] != roles[pool]
            or sources[0]["source_id"] != frozen["fixture_or_seed_source"]
            or record["pipeline"].get("training_source_ids") != []):
        raise ValueError("Expected one matching development or validation source without training")
    if type(plan.get("allow_retry")) is not bool:
        raise ValueError("Declare allow_retry explicitly")

    budget = plan.get("budget")
    if not isinstance(budget, dict):
        raise ValueError("Missing budget")
    games = budget.get("games")
    seconds = budget.get("compute_seconds")
    rate = plan.get("seconds_per_game")
    if (type(games) is not int or not 0 < games <= DAILY_GAMES
            or type(seconds) is not int or not 0 < seconds <= EXPERIMENT_SECONDS
            or type(rate) not in (int, float) or not 0 < rate <= seconds / games
            or type(budget.get("usd")) not in (int, float) or budget["usd"] != 0):
        raise ValueError("Invalid or infeasible game, time or cost budget")
    stops = plan.get("stop_points")
    if (not isinstance(stops, list) or not stops or stops[-1] != games
            or any(type(n) is not int or n <= 0 or n % 2 for n in stops)
            or stops != sorted(set(stops))):
        raise ValueError("Increasing paired-game stop points must end at game budget")
    if "iteration" in plan:
        import research_iteration
        research_iteration.validate(plan)
    return record["experiment_id"]


def _checksum(events):
    payload = json.dumps(events, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(payload).hexdigest()


class _Transaction(dict):
    def __init__(self, events):
        super().__init__(mode="idle", experiments={}, events=[])
        self.previous = "idle"
        for event in events:
            self._apply(event)

    def _validate_recovery(self, experiment_id, attempt_id, data, retry):
        item = self["experiments"].get(experiment_id)
        if not item or item["attempt_id"] != attempt_id:
            raise ValueError("Unknown or stale attempt")
        if retry and (self["mode"] != "running" or item["plan"]["allow_retry"] is not True):
            raise ValueError("Retry blocked by controller or plan")
        validate_recovery_event(self, experiment_id, attempt_id, data, retry)

    def _apply(self, event):
        if event["action"] == "queue":
            self["experiments"][event["experiment_id"]] = {
                "plan": event["plan"], "attempt_id": event["attempt_id"], "evidence": []
            }
        elif event["action"] == "meter":
            research_meter.apply(self, event)
        elif event["action"] == "meter_exception":
            self["meter_exception"] = event
        elif event["action"] == "meter_expired":
            self.pop("meter_exception", None)
        elif event["action"] == "simulation":
            self.update(simulation=True, pending={}, delivery_failures=[])
        elif event["action"] == "schedule":
            self["schedule"] = event
            for report in event["reports"]:
                self["pending"][report["id"]] = report
        elif event["action"] == "delivery":
            key = event["report_id"]
            if event["success"]:
                del self["pending"][key]
                if key in self["delivery_failures"]:
                    self["delivery_failures"].remove(key)
            else:
                self["delivery_failures"].append(key)
        elif event["action"] in {"pause", "stop", "resume", "start"}:
            if self["mode"] in {"running", "idle"}:
                self.previous = self["mode"]
            self["mode"] = event["mode"]
        elif event["action"] == "offline":
            item = self["experiments"][event["experiment_id"]]
            item["offline"] = event["sha256"]
            item["evidence"].append("arena:" + event["sha256"])
        elif event["action"] == "evidence":
            self["experiments"][event["experiment_id"]]["evidence"].append(event["reference"])
        elif event["action"] == "recovery":
            # Replay with the same prerequisites as new events. An older writer
            # may have recorded a release before its evidence was linked.
            self._validate_recovery(event["experiment_id"], event["attempt_id"], event["data"], event["retry"])
            if event["retry"]:
                item = self["experiments"][event["experiment_id"]]
                identity, number = split_attempt(item["attempt_id"])
                item["attempt_id"] = attempt_id(identity, number + 1)
        elif event["action"] not in {"reserve", "usage", "finish", "iteration", "qualification"}:
            raise ValueError("Unknown queue event")
        self["events"].append(event)

    def append(self, action, reason, **details):
        """Resource accounting extension. Finishing remains legal during a stop."""
        if action not in {"reserve", "usage", "finish"}:
            raise ValueError("Expected a resource event")
        if action == "reserve" and self["mode"] in {"paused", "stopped"}:
            raise ValueError("Admission blocked by controller")
        if action == "reserve" and "meter" in self:
            now = datetime.fromisoformat(details["since"])
            if reason_blocked := research_meter.blocker(self, now, details["experiment"], details["attempt"]):
                raise ValueError(reason_blocked)
        self._append(action, reason, **details)

    def _append(self, action, reason, **details):
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("reason required")
        self._apply(dict(action=action, reason=reason, at=datetime.now(timezone.utc).isoformat(), **details))

    def expire_meter(self, now):
        if owner := self.get("meter_exception"):
            if now >= datetime.fromisoformat(owner["expires_at"]):
                self._append("meter_expired", "Owner exception expired", attempt_id=owner["attempt_id"])

    def pause(self, reason):
        if self["mode"] in {"idle", "running"}:
            self._append("pause", reason, mode="paused")

    def record_recovery(self, experiment_id, attempt_id, reason, data, *, retry=False):
        """Extension for recovery, which verifies worker loss and reconciles evidence."""
        self._append("recovery", reason, experiment_id=experiment_id, attempt_id=attempt_id,
                    data=data, retry=retry)


class Controller:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.history = self.root / "queue.json"

    def _read_events(self):
        journal = json.loads(self.history.read_text())
        events = journal.get("events") if isinstance(journal, dict) else None
        if (not isinstance(events, list) or journal.get("version") != 1
                or journal.get("sha256") != _checksum(events)):
            raise ValueError("Invalid research journal, restore from backup")
        return events

    def read_snapshot(self):
        """Read one atomically published journal without initializing or changing it."""
        return _Transaction(self._read_events())

    @contextmanager
    def locked_status(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.root / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            lock.seek(0, os.SEEK_END)
            try:
                events = self._read_events()
            except FileNotFoundError:
                if lock.tell() or (self.root / "queue.sqlite").exists():
                    raise ValueError("Missing research journal, restore from backup")
                self._commit([])
                events = []
            if not lock.tell():
                lock.write("initialized")
                lock.flush()
                os.fsync(lock.fileno())
            state = _Transaction(events)
            yield state
            if len(state["events"]) != len(events):
                self._commit(state["events"])

    def _commit(self, events):
        # A crash leaves either the entire prior journal or the entire new journal.
        with tempfile.NamedTemporaryFile(dir=self.root, mode="w", delete=False) as stream:
            pending = Path(stream.name)
            try:
                json.dump({"version": 1, "events": events, "sha256": _checksum(events)}, stream, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(pending, self.history)
                directory = os.open(self.root, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                pending.unlink(missing_ok=True)

    def status(self):
        try:
            return dict(self.read_snapshot())
        except FileNotFoundError:
            if (self.root / "queue.lock").exists() or (self.root / "queue.sqlite").exists():
                raise ValueError("Missing research journal, restore from backup")
            return dict(_Transaction([]))

    def queue(self, plan, reason):
        identity = _validate_plan(plan)
        with self.locked_status() as state:
            if identity in state["experiments"]:
                if state["experiments"][identity]["plan"] != plan:
                    raise ValueError("Frozen plan conflict for " + identity)
            else:
                import research_iteration
                research_iteration.protect_validation(state, plan)
                if "iteration" in plan:
                    research_iteration.freeze(state, plan)
                state._append("queue", reason, experiment_id=identity, attempt_id=attempt_id(identity), plan=plan)
            return dict(state)

    def record_meter(self, used, reset_at, reason, *, observed_at=None, reconcile=False):
        with self.locked_status() as state:
            observed = observed_at or datetime.now(timezone.utc)
            state._append("meter", reason, reconcile=reconcile, **research_meter.reading(used, reset_at, observed))
            return research_meter.status(state, observed)

    def approve_meter(self, attempt_id, expires_at, reason, *, now=None):
        with self.locked_status() as state:
            now = now or datetime.now(timezone.utc)
            state._append("meter_exception", reason, **research_meter.approval(state, attempt_id, expires_at, now))
            return research_meter.status(state, now)

    def start(self, reason):
        with self.locked_status() as state:
            if state["mode"] == "idle":
                state._append("start", reason, mode="running")
            elif state["mode"] != "running":
                raise ValueError("Explicit resume required")
            return dict(state)

    def pause(self, reason):
        with self.locked_status() as state:
            state.pause(reason)
            return dict(state)

    def stop(self, reason):
        with self.locked_status() as state:
            if state["mode"] != "stopped":
                state._append("stop", reason, mode="stopped")
            return dict(state)

    def resume(self, reason):
        with self.locked_status() as state:
            if state.get("schedule", {}).get("expired"):
                raise ValueError("Campaign expired")
            if state["mode"] in {"paused", "stopped"}:
                state._append("resume", reason, mode=state.previous)
            return dict(state)

    def link_evidence(self, experiment_id, attempt_id, reference, reason):
        with self.locked_status() as state:
            item = state["experiments"].get(experiment_id)
            if not item or attempt_id != item["attempt_id"]:
                raise ValueError("Unknown or stale attempt")
            if not isinstance(reference, str) or not reference.strip():
                raise ValueError("Evidence reference required")
            if reference not in item["evidence"]:
                state._append("evidence", reason, experiment_id=experiment_id,
                             attempt_id=attempt_id, reference=reference)
            return dict(state)

    def execute(self, experiment_id, *, godot="godot", probe=None):
        if self.status().get("simulation"):
            raise ValueError("Execution unavailable in simulations")
        import research_execution
        return research_execution.execute(self, experiment_id, godot, probe)

    def confirmation(self, path, *, approved_sha256):
        import research_offline
        return research_offline.confirmation(self, path, approved_sha256)

    def import_evidence(self, experiment_id, path, *, approved_sha256):
        import research_offline
        return research_offline.ingest(self, experiment_id, path, approved_sha256)

    def offline_evidence(self, experiment_id):
        import research_offline
        return research_offline.load(self, experiment_id)

    def report(self, experiment_id):
        if result := self.offline_evidence(experiment_id):
            return result[0]
        import research_execution
        return research_execution.report(self, experiment_id)

    def replay(self, experiment_id, game_id):
        if result := self.offline_evidence(experiment_id):
            trace, = [t for t in result[1] if t["game_id"] == game_id]
            return trace
        import research_execution
        return research_execution.replay(self, experiment_id, game_id)

    def iterate(self, review):
        import research_iteration
        return research_iteration.iterate(self, review)

    def rebuild(self):
        """Publish a disposable read-only snapshot for analysis."""
        with self.locked_status() as state, tempfile.TemporaryDirectory(dir=self.root) as tmp:
            snapshot = Path(tmp) / "queue.sqlite"
            with closing(sqlite3.connect(snapshot)) as db, db:
                db.execute("CREATE TABLE experiments (experiment_id TEXT PRIMARY KEY, attempt_id TEXT, plan TEXT, evidence TEXT)")
                db.executemany("INSERT INTO experiments VALUES (?, ?, ?, ?)", (
                    (key, item["attempt_id"], json.dumps(item["plan"]), json.dumps(item["evidence"]))
                    for key, item in state["experiments"].items()
                ))
                db.execute("CREATE TABLE events (sequence INTEGER PRIMARY KEY, action TEXT, event TEXT)")
                db.executemany("INSERT INTO events(action, event) VALUES (?, ?)", (
                    (event["action"], json.dumps(event)) for event in state["events"]
                ))
            os.replace(snapshot, self.root / snapshot.name)
            return dict(state)

    @classmethod
    def new_simulation(cls, root):
        controller = cls(root)
        controller.root.mkdir(mode=0o700)
        with controller.locked_status() as state:
            state._append("simulation", "Synthetic fixtures only")
        return controller

    def schedule(self, now, *, simulation_start=None, conditions=None):
        if simulation_start is None:
            return {"status": "disabled"}
        if not self.history.exists():
            raise ValueError("Requires a fresh simulation directory")
        from research_schedule import check
        with self.locked_status() as state:
            return check(state, now, simulation_start, conditions)

    def delivery(self, report_id, *, success):
        """Record a simulated receipt, without sending anything."""
        with self.locked_status() as state:
            if type(success) is not bool or not state.get("simulation"):
                raise ValueError("Expected simulated receipt")
            if report_id not in state["pending"]:
                if any(e["action"] == "delivery" and e["report_id"] == report_id for e in state["events"]):
                    return
                raise ValueError("Unknown report")
            if success or report_id not in state["delivery_failures"]:
                state._append("delivery", "Simulated receipt", report_id=report_id, success=success)

    def dry_run(self, plan):
        identity = _validate_plan(plan)
        games = plan["budget"]["games"]
        return {"experiment_id": identity, "games": games, "usd": 0,
                "estimated_compute_seconds": games * plan["seconds_per_game"], "games_launched": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Private local controller directory")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("dry-run", "queue", "status", "start", "pause", "resume", "stop", "rebuild"):
        command = commands.add_parser(action)
        if action == "status":
            command.add_argument("--overview", action="store_true", help="Redacted read-only dashboard overview")
        if action in ("dry-run", "queue"):
            command.add_argument("plan", type=Path)
        if action not in ("dry-run", "status", "rebuild"):
            command.add_argument("--reason", required=True)
    for action in ("execute", "report", "replay"):
        command = commands.add_parser(action)
        command.add_argument("experiment_id")
        if action == "execute":
            command.add_argument("--godot", default="godot")
        if action == "replay":
            command.add_argument("game_id")
    command = commands.add_parser("recovery-preview")
    command.add_argument("plans", type=Path)
    command.add_argument("--live-workers", help="Verified JSON list of live worker IDs")
    command = commands.add_parser("confirmation")
    command.add_argument("receipt", type=Path)
    command.add_argument("--approved-sha256", required=True)
    command = commands.add_parser("meter")
    command.add_argument("used", type=int)
    command.add_argument("--reconcile", action="store_true")
    command.add_argument("--reset-at", required=True, type=datetime.fromisoformat)
    command.add_argument("--reason", required=True)
    command = commands.add_parser("approve-meter")
    command.add_argument("attempt_id")
    command.add_argument("--expires-at", required=True, type=datetime.fromisoformat)
    command.add_argument("--reason", required=True)
    command = commands.add_parser("import-evidence")
    command.add_argument("experiment_id")
    command.add_argument("bundle", type=Path)
    command.add_argument("--approved-sha256", required=True)
    commands.add_parser("iterate").add_argument("review", type=Path)
    args = parser.parse_args()
    controller = Controller(args.root)
    try:
        if args.action in ("dry-run", "queue"):
            plan = json.loads(args.plan.read_text())
            result = controller.dry_run(plan) if args.action == "dry-run" else controller.queue(plan, args.reason)
        elif args.action == "recovery-preview":
            from research_recovery import Recovery
            workers = None
            if args.live_workers is not None:
                ids = json.loads(args.live_workers)
                if not isinstance(ids, list) or len(set(ids)) != len(ids):
                    raise ValueError("Expected distinct live workers")
                workers = set(ids)
            result = Recovery(controller).preview(json.loads(args.plans.read_text()), live_workers=workers)
        elif args.action == "confirmation":
            result = controller.confirmation(args.receipt, approved_sha256=args.approved_sha256)
        elif args.action == "meter":
            result = controller.record_meter(args.used, args.reset_at, args.reason, reconcile=args.reconcile)
        elif args.action == "approve-meter":
            result = controller.approve_meter(args.attempt_id, args.expires_at, args.reason)
        elif args.action == "import-evidence":
            result = controller.import_evidence(args.experiment_id, args.bundle, approved_sha256=args.approved_sha256)
        elif args.action == "iterate":
            result = controller.iterate(json.loads(args.review.read_text()))
        elif args.action == "execute":
            result = controller.execute(args.experiment_id, godot=args.godot)
        elif args.action == "report":
            result = controller.report(args.experiment_id)
        elif args.action == "replay":
            result = controller.replay(args.experiment_id, args.game_id)
        elif args.action == "status":
            if args.overview:
                from research_dashboard import Dashboard
                result = Dashboard(root=args.root).summary()["operations"]
            else:
                result = controller.read_snapshot()
        elif args.action == "rebuild":
            result = controller.rebuild()
        else:
            result = getattr(controller, args.action)(args.reason)
    except (KeyError, TypeError, IndexError, AttributeError):
        print(json.dumps({"error": "Malformed research inputs or evidence"}), file=sys.stderr)
        return 1
    except (OSError, ValueError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
