"""Controller accounting for explicitly approved V2 training. No worker launcher."""
from datetime import datetime
import hashlib
import json
import re

from experiment_records import check_pools, validate_record
import learning_plan
from research_execution import private_root
from research_comparison import report
from research_resources import Admission, _Ledger


def intact(root, digest, *, directory="checkpoints"):
    if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
        return False
    path = root / directory / digest
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return False
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == digest
    except OSError:
        return False


def attempts(events):
    runs = {}
    for event in events:
        if event["action"] == "reserve" and "training" in event:
            runs.setdefault(event["experiment"], []).append(event)
    return runs


def training_blocker(root, state, record, ledger, request=None):
    scope = root / "v2-approval.json"
    if (state["mode"] != "running" or state.get("simulation") or record["experiment_id"] in state["experiments"]
            or not scope.is_file() or scope.is_symlink()):
        return "inactive_v2"
    try:
        approval = json.loads(scope.read_text(), object_pairs_hook=learning_plan.unique_fields)
        if "issue_plan" in record["frozen_conditions"]:
            plan = record["frozen_conditions"]["issue_plan"]
            if (not isinstance(approval["records"], list)
                    or approval.get("registry") != plan["registry"]
                    or any(e["action"] == "reserve" and e["experiment"] == record["experiment_id"]
                           and e.get("training") != record for e in state["events"])
                    or not any(json.dumps(candidate, sort_keys=True) == json.dumps(record, sort_keys=True)
                               for candidate in approval["records"])):
                return "inactive_v2"
        remaining = (datetime.fromisoformat(approval["expires_at"]) - ledger.now).total_seconds()
        if (approval["scope"] != "v2-training" or record not in approval["records"]
                or remaining <= 0 or (request and request.seconds > remaining)):
            return "inactive_v2"
    except (OSError, TypeError, KeyError, ValueError):
        return "inactive_v2"
    purpose = "selection" if any(s["role"] == "unfamiliar_evaluation" for s in record["data_sources"]) else "diagnosis"
    try:
        check_pools(record, approval.get("registry"), purpose)
    except (TypeError, ValueError):
        return "invalid_training"
    if request:
        limits = record["frozen_conditions"]["budget"]
        history = [row for row in ledger.rows.values() if row["experiment"] == request.experiment]
        if (request.seconds + sum(r["seconds"] for r in history) > limits["compute_seconds"]
                or request.games + sum(r["games"] for r in history) > limits["games"]):
            return "record_budget"
    return None


def _matches_comparison(frozen, checkpoint):
    expected = frozen["challenger"]["model_or_checkpoint"].removeprefix("sha256:")
    return frozen["phase"] == "comparison" and checkpoint == expected


def validate_dispatch(record, request, *, resume_from=None):
    frozen = validate_record(record)["frozen_conditions"]
    compute_only = resume_from is not None and frozen.get("phase") == "training" and request.games == 0
    if reason := request.invalid_reason(compute_only=compute_only):
        raise ValueError(reason)
    budget = frozen.get("budget")
    phase = frozen.get("phase")
    if (record["experiment_id"] != request.experiment or record["status"] != "planned"
            or record["measurements"] or "backfill" in record
            or frozen["execution"]["runner_type"] != "local"
            or type(frozen.get("generation")) is not int or frozen["generation"] < 1
            or phase not in ("calibration", "training", "comparison")
            or frozen["execution"]["worker_count"] != 1
            or not isinstance(budget, dict)
            or any(type(budget.get(key)) is not int or budget[key] < 1 for key in ("games", "compute_seconds"))
            or (phase == "training") != bool(record["pipeline"].get("training_source_ids"))):
        raise ValueError("invalid_training")
    if "issue_plan" in frozen and phase == "training":
        spec = frozen["issue_plan"]
        inputs = spec["inputs"]
        evaluation = inputs[frozen["fixture_or_seed_source"]]
        source, = record["pipeline"]["training_source_ids"]
        if inputs[source] == evaluation:
            raise ValueError("overlapping_inputs")
        binding = dict(learning_plan.C0, revision=frozen["code_revision"].removeprefix("git:"),
                       data_sha256=inputs[source], split_sha256=evaluation)
        learning_plan.verify_binding(spec["snapshot"], binding, spec["recipe"])
    return compute_only


class Training(Admission):
    def dispatch(self, record, request, *, resume_from=None):
        compute_only = validate_dispatch(record, request, resume_from=resume_from)
        private_root(self.controller)
        sample = self._sample()
        with self.controller.locked_status() as state:
            previous = attempts(state["events"]).get(request.experiment, [])
            if previous:
                last = previous[-1]["attempt"]
                result = next((e for e in state["events"] if e["action"] == "finish" and e["attempt"] == last), None)
                if not result or not result.get("failed") or previous[-1]["training"] != record:
                    raise ValueError("duplicate_dispatch")
                if result.get("checkpoint") != resume_from or not intact(self.controller.root, resume_from):
                    raise ValueError("invalid_checkpoint")
            elif resume_from is not None:
                raise ValueError("unexpected_checkpoint")
            reason = self._admit_locked(state, request, sample, reserve=True, training=record, compute_only=compute_only)
        if reason:
            raise ValueError(reason)

    def settle(self, attempt, *, seconds, games, checkpoint, interrupted=False):
        with self.controller.locked_status() as state:
            row = _Ledger(state["events"], self.clock()).rows.get(attempt, {})
            if "training" not in row:
                raise ValueError("unknown_training_attempt")
            frozen = row["training"]["frozen_conditions"]
            phase = frozen["phase"]
            if ((phase == "comparison" and not _matches_comparison(frozen, checkpoint))
                    or ((phase == "training" or checkpoint is not None) and not intact(self.controller.root, checkpoint))):
                checkpoint = None
                interrupted = True
            if type(seconds) is int and seconds > row["seconds"]:
                interrupted = True
            if self._finish_locked(state, attempt, seconds, games, interrupted, True, checkpoint=checkpoint):
                return
        raise ValueError("invalid_usage")


def measurements(root, planned, run):
    """Read only designated aggregates for this version, never raw orders or human traces."""
    path = root / "records" / (run["id"] + ".json")
    if not run["verified"] or path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        return
    try:
        record = validate_record(json.loads(path.read_text()))
        if (record["status"] not in ("in_progress", "completed") or "backfill" in record
                or record["evidence_quality"] not in ("reproducible_raw_output", "recorded_summary")
                or any(record[key] != planned[key] for key in ("experiment_id", "created_at", "frozen_conditions", "data_sources"))
                or record["pipeline"]["training_source_ids"] != planned["pipeline"]["training_source_ids"]
                or any("measurement_correction" in a for a in record["amendments"])):
            return
    except (OSError, ValueError, TypeError, KeyError):
        return

    def latest(key):
        for row in reversed(record["measurements"]):
            value = row["raw_metrics"].get(key)
            if isinstance(value, dict) and value.get("checkpoint") == run["checkpoint"]:
                return value
        return {}

    series = latest("creator")
    wins, total = series.get("ai_wins"), series.get("total_games")
    if type(wins) is int and type(total) is int and total > 0 and 0 <= wins <= total:
        run["creator"] = dict(ai_wins=wins, total_games=total)
    data = latest("learning")
    if data and all(record[key] == planned[key] for key in ("hypothesis", "controlled_change")):
        run["report"] = report(record, data)
    rows = data.get("rows")
    if type(rows) is int and rows >= 0:
        run["rows"] = rows
    if data.get("retention") in ("active", "archived"):
        run["retention"] = data["retention"]
    replay = data.get("replay_sha256")
    if isinstance(replay, str) and re.fullmatch("[0-9a-f]{64}", replay):
        run["replay_sha256"] = replay
    score = data.get("sentinel_score")
    if type(score) in (float, int) and 0 <= score <= 1:
        run["score"] = score
        baseline = data.get("matched_control_score")
        if type(baseline) in (float, int) and 0 <= baseline <= 1:
            run["gain_pp_per_hour"] = (score - baseline) * 100 * 3600 / run["seconds"]
        run["validated"] = (data.get("validated") is True and record["status"] == "completed"
                            and _matches_comparison(planned["frozen_conditions"], run["checkpoint"])
                            and run["status"] == "completed" and run["retention"] == "active"
                            and any(s["role"] == "unfamiliar_evaluation" for s in record["data_sources"]))


def learning_summary(root, events):
    results = {e["attempt"]: e for e in events if e["action"] == "finish"}
    runs = []
    for exp, history in attempts(events).items():
        settled = [results[e["attempt"]] for e in history if e["attempt"] in results]
        last = settled[-1] if settled else {}
        digest = last.get("checkpoint")
        status = "interrupted" if last.get("failed") else "completed"
        if len(settled) < len(history):
            status = "running"
        frozen = history[0]["training"]["frozen_conditions"]
        runs.append(dict(id=exp, status=status, checkpoint=digest, verified=intact(root, digest),
                         generation=frozen["generation"], phase=frozen["phase"], attempts=len(history),
                         limits={key: frozen["budget"][key] for key in ("games", "compute_seconds")},
                         resumed_from=[results[e["attempt"]]["checkpoint"] for e in history[:-1]],
                         games=sum(e["games"] for e in settled), seconds=sum(e["seconds"] for e in settled),
                         incremental_usd=sum(e["incremental_usd"] for e in history),
                         score=None, rows=None, gain_pp_per_hour=None, validated=False,
                         retention=None, creator=None, replay_sha256=None, report=None))
        measurements(root, history[0]["training"], runs[-1])
    runs.sort(key=lambda run: run["generation"])
    best = max((run for run in runs if run["validated"]), key=lambda run: run["score"], default=None)
    return dict(runs=runs, best_validated=best["checkpoint"] if best else None)
