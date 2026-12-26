"""Offline, digest-pinned Arena evidence for predeclared comparison arms."""
from datetime import datetime, timedelta
import json
import os
import re
from pathlib import Path
import tempfile

import weakness_report
from full_game_gate import VERSION
from arena_comparison import verify_pair
from research_evidence import load_controller, verify_conduct, verify_settings
from research_execution import complete, digest, encode, experiment, match, private_root, read, verify_match


def verified(item, data, sha):
    plan = item["plan"]
    elapsed = data["elapsed_seconds"]
    if (data["plan_sha256"] != digest(encode(plan)) or type(elapsed) is not int
            or not 0 < elapsed <= plan["budget"]["compute_seconds"]):
        raise ValueError("Invalid frozen plan or budget")
    matched = match(plan, registry=data["registry"])
    matches = data["matches"]
    if len(matches) != len(matched[1]):
        raise ValueError("Incomplete sample")
    games, traces = [], []
    for game_id, result in zip(matched[1], matches):
        manifest, trace = result["manifest"], result["trace"]
        verify_settings(matched[0], manifest)
        game = verify_match(plan, matched, game_id, manifest, trace)
        verify_conduct(plan["record"], manifest, game, trace, *trace["history"])
        games.append(dict(game, attempt=item["attempt_id"], replay=digest(encode(result))))
        traces.append(trace)
    for first, second in zip(games[::2], games[1::2]):
        verify_pair(first, second)
    start = data["started_at"]
    end = datetime.fromisoformat(start.replace("Z", "+00:00")) + timedelta(seconds=elapsed)
    record = complete(plan, games, start, elapsed, ended=end.isoformat())
    return dict(record=record, games=games, sha256=sha), traces


def load(controller, exp):
    item = experiment(controller.status(), exp)
    if sha := item.get("offline"):
        private_root(controller)
        return verified(item, read(controller, item["attempt_id"], sha), sha)


def approved_payload(path, approved_sha256):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular local bundle")
    payload = path.read_bytes()
    sha = digest(payload)
    if sha != approved_sha256:
        raise ValueError("Unapproved evidence digest")
    return payload


def ingest(controller, exp, path, approved_sha256):
    private_root(controller)
    payload = approved_payload(path, approved_sha256)
    sha = approved_sha256
    data = json.loads(payload)
    snapshot = controller.status()
    item = experiment(snapshot, exp)
    attempt = item["attempt_id"]
    comparisons = [(entry["plan"]["iteration"]["control"], trial)
                   for trial, entry in snapshot["experiments"].items() if "iteration" in entry["plan"]]
    pairs = [pair for pair in comparisons if exp in pair]
    if len(pairs) != 1:
        raise ValueError("Freeze the comparison first")
    pair = pairs[0]
    if (item["evidence"] or any(e.get("attempt") == attempt
                               or (e.get("attempt_id") == attempt and e["action"] == "recovery")
                               or exp in e.get("decision", {}).get("closed_arms", [])
                               for e in snapshot["events"])):
        raise ValueError("Expected unused comparison arm")
    run, traces = verified(item, data, sha)

    class Pending:
        def offline_evidence(self, identity):
            if identity == exp:
                return run, traces
            return load_controller(controller, identity)

    other = next(arm for arm in pair if arm != exp)
    if experiment(snapshot, other)["evidence"]:
        weakness_report.report([pair], Pending())
    else:
        weakness_report.read_run(exp, Pending())
        weakness_report.measures(list(zip(run["games"], traces)))
    with controller.locked_status() as state:
        if state["events"] != snapshot["events"]:
            raise ValueError("Queue changed during verification, recheck evidence")
        folder = controller.root / "artifacts" / attempt
        if folder.is_symlink():
            raise ValueError("Unsafe artifact path")
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        os.replace(output.name, folder / sha)
        state._append("offline", "Verified external measurement", experiment_id=exp, attempt=attempt, sha256=sha)
        return dict(experiment_id=exp, sha256=sha, games=len(run["games"]))


def confirmation(controller, path, approved_sha256):
    """Consume a separately approved, compact verdict. No pool or gate invocation."""
    private_root(controller)
    receipt = json.loads(approved_payload(path, approved_sha256))
    if (set(receipt) != {"gate_version", "verdict", "validation", "candidate_sha256", "conditions_sha256"}
            or receipt["gate_version"] != VERSION or receipt["verdict"] != "pass"
            or not re.fullmatch("[0-9a-f]{64}", receipt["conditions_sha256"])):
        raise ValueError("Expected independent full-game pass receipt")
    with controller.locked_status() as state:
        reviews = [e for e in state["events"] if e["action"] == "iteration"
                   and e["decision"]["link"] == receipt["validation"]]
        if len(reviews) != 1:
            raise ValueError("Unknown validation")
        review = reviews[0]
        decision = review["decision"]
        if (decision["maturity"] != "Validated" or not decision["owner_review"]
                or receipt["candidate_sha256"] != digest(encode(decision["candidate"]))):
            raise ValueError("Expected validated candidate")
        result = dict(attempt_id=review["attempt_id"], maturity="Promotion-ready",
                      owner_review=True, receipt_sha256=approved_sha256)
        for event in state["events"]:
            if event["action"] == "qualification" and event["attempt_id"] == result["attempt_id"]:
                if event["receipt_sha256"] != approved_sha256:
                    raise ValueError("Already qualified")
                return result
        state._append("qualification", "Independent gate pass for owner review", **result)
        return result
