"""Issue-number front end for the private V2 controller."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess

from experiment_records import check_pools
from research_controller import Controller, DAILY_GAMES, EXPERIMENT_SECONDS
from research_execution import local_conditions
from research_learning import Training, attempts, intact, learning_summary, validate_dispatch
from research_resources import Request


def present(root, digest):
    path = root / "inputs" / digest
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def resolve(root, issue):
    plans = root / "plans"
    files = list(plans.glob(f"{issue}-*.json"))
    if len(files) != 1 or plans.is_symlink() or files[0].is_symlink():
        raise ValueError("missing_or_ambiguous_plan")
    record = json.loads(files[0].read_text())
    frozen = record["frozen_conditions"]
    spec = frozen["issue_plan"]
    budget = frozen["budget"]
    request = Request(record["experiment_id"], f"issue-{issue}-v{spec['version']}",
                      budget["compute_seconds"], budget["games"], 0)
    validate_dispatch(record, request)
    if (type(spec["issue"]) is not int or issue != spec["issue"] or issue < 1
            or type(spec["version"]) is not int or spec["version"] < 1
            or files[0].name != f"{issue}-v{spec['version']}.json"
            or set(spec) != {"issue", "version", "recipe", "registry", "inputs"}
            or not re.fullmatch("[a-zA-Z0-9_-]{1,64}", spec["recipe"])
            or not re.fullmatch("git:[a-f0-9]{40}", frozen["code_revision"])
            or set(budget) != {"games", "compute_seconds"}
            or request.seconds > EXPERIMENT_SECONDS or request.games > DAILY_GAMES
            or record.get("run_binding") or record["raw_evidence"] or record["pipeline"]["cycles"]):
        raise ValueError("incompatible_plan")
    roles = {s["source_id"]: s["role"] for s in record["data_sources"]}
    purpose = "selection" if "unfamiliar_evaluation" in roles.values() else "diagnosis"
    check_pools(record, spec["registry"], purpose)
    datasets = {d["source_id"]: d for d in spec["registry"]["datasets"]}
    if (set(datasets) != set(roles) or set(spec["inputs"]) != set(roles)
            or "targeted_human_example" in roles.values() or spec["registry"].get("retired")):
        raise ValueError("incompatible_inputs")
    seeds = datasets[frozen["fixture_or_seed_source"]]["seeds"]
    if ("seeds" in frozen and frozen["seeds"] != seeds
            or any(len(set(d["seeds"])) != len(d["seeds"]) for d in datasets.values())):
        raise ValueError("incompatible_seeds")
    inputs, missing = [], []
    for name, role in roles.items():
        digest = spec["inputs"][name]
        if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", name) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("invalid_input")
        inputs.append(dict(source=name, split=role, seeds=datasets[name]["seeds"]))
        if not present(root, digest):
            missing.append(name)
    revision = frozen["code_revision"][4:]
    if subprocess.run(["git", "cat-file", "-e", revision + "^{commit}"], cwd=Path(__file__).parent,
                      capture_output=True).returncode:
        missing.append("revision")
    if frozen["phase"] == "comparison":
        checkpoint = frozen["challenger"]["model_or_checkpoint"].removeprefix("sha256:")
        if not intact(root, checkpoint):
            missing.append("checkpoint")
    outputs = ["experiment_record"]
    if frozen["phase"] == "training":
        outputs.append("checkpoint")
    return record, request, dict(issue=issue, version=spec["version"], revision=revision,
                                 recipe=spec["recipe"], phase=frozen["phase"], inputs=inputs,
                                 budget=dict(**budget, incremental_usd=0), outputs=outputs,
                                 scope="v2-training", missing=missing, valid=not missing)


def progress(controller, record, request, view):
    view.update(status="planned", games=0, seconds=0, decision=None,
                next_action="restore_inputs" if view["missing"] else "review_approval")
    if not controller.history.exists() and not (controller.root / "queue.lock").exists():
        return
    state = controller.read_snapshot()
    view["controller"] = state["mode"]
    history = attempts(state["events"]).get(request.experiment, [])
    if request.experiment in state["experiments"] or any(
            event["action"] == "reserve" and (
                (event["attempt"] == request.attempt and event["experiment"] != request.experiment)
                or (event["experiment"] == request.experiment and event.get("training") != record))
            for event in state["events"]):
        raise ValueError("identity_conflict")
    if not history:
        return
    ids = {event["attempt"] for event in history}
    events = [event for event in state["events"] if event.get("attempt") in ids]
    run, = learning_summary(controller.root, events)["runs"]
    view.update({key: run[key] for key in ("status", "games", "seconds", "attempts", "score", "verified")})
    if run["status"] == "running":
        view["games"] += max((e["games"] for e in events if e["action"] == "usage"
                              and e["attempt"] == history[-1]["attempt"]), default=0)
    view["next_action"] = {"running": "monitor_worker", "interrupted": "review_interruption",
                           "completed": "review_evidence"}[run["status"]]
    if run["report"] and run["report"]["history"]:
        view["decision"] = run["report"]["history"][-1]["status"]
        view["next_action"] = "review_question_history"


def main(args, *, probe=None, clock=lambda: datetime.now(timezone.utc)):
    parser = argparse.ArgumentParser(prog="scripts/ai experiment", allow_abbrev=False)
    parser.add_argument("command", choices=["plan", "validate", "run", "status", "report"])
    parser.add_argument("--issue", type=int, required=True)
    parser.add_argument("--root", type=Path, required=True, help="shared private controller directory")
    options = parser.parse_args(args)
    try:
        record, request, view = resolve(options.root, options.issue)
        controller = Controller(options.root)
        if options.command in {"status", "report"}:
            progress(controller, record, request, view)
        if options.command == "run":
            if not view["valid"]:
                print(json.dumps(view))
                return 1
            if controller.read_snapshot()["mode"] != "running":
                print(json.dumps(dict(error="inactive_controller")))
                return 1
            worker = Training(options.root, probe=probe or (lambda: local_conditions(options.root)), clock=clock)
            try:
                worker.dispatch(record, request)
            except ValueError as error:
                reason = str(error)
                if reason not in {"inactive_v2", "duplicate_dispatch", "duplicate_attempt", "invalid_checkpoint",
                                  "record_budget", "concurrency", "reconciliation_required"}:
                    reason = "admission_blocked"
                print(json.dumps(dict(error=reason)))
                return 1
            view.update(status="reserved", attempt=request.attempt, next_action="hand_off_to_worker")
        print(json.dumps(view))
        return int(options.command == "validate" and not view["valid"])
    except (ValueError, TypeError, KeyError, OSError, AttributeError, IndexError):
        print(json.dumps(dict(error="invalid_plan_or_state")))
        return 1
