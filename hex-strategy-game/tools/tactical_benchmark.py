"""Supervised public tactical diagnostic. Results are from Sentinel's perspective."""
import argparse
import hashlib
from collections import Counter
import json
import math
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import time
from uuid import uuid4

import confirmation
import experiment_records as records
import handwritten_arena
from handwritten_arena import PROJECT, ROLES, TARGET_MS, clean_revision
from research_resources import Request
from sentinel_screen import ARMS, roster, shared_admission
from tactical_six import CAP, FAMILIES, IDENTITY, TacticalSuite


def report(pairs, revision):
    plan = {role: dict(name=name, own=4, replies=4) for role, name in zip(ROLES, ARMS)}
    observed = dict(rules_version=revision, plan=plan)
    rows, starts = [], {}
    times = {name: [] for name in ARMS}
    for seed, (manifest, traces) in zip(FAMILIES, pairs, strict=True):
        verified = confirmation._pair(seed, 0, manifest, traces, observed, IDENTITY, starts)
        for row, game, trace in zip(verified, manifest["games"], traces):
            if game["max_turns"] != CAP or game["base_scenario_id"] != FAMILIES[seed]:
                raise ValueError("unexpected tactical cap or formation")
            row.update(formation=FAMILIES[seed], turns=game["turns_played"], reason=game["termination_reason"])
            rows.append(row)
            for role, name in zip(ROLES, ARMS):
                times[name].extend(turn[game[role + "_group"]] for turn in trace["decision_times_ms"])

    def counts(group):
        totals = Counter(row["outcome"] for row in group)
        return {key: totals[key] for key in ("win", "loss", "draw", "turn_cap")}

    def split(field, names):
        return {key: counts(row for row in rows if row[field] == key) for key in names}

    def timing(samples):
        return dict(decisions=len(samples), p95_ms=sorted(samples)[math.ceil(.95 * len(samples)) - 1],
                    maximum_ms=max(samples), target_misses=sum(t > TARGET_MS for t in samples))

    return dict(suite=IDENTITY, revision=revision, promotion_gate="diagnostic_only", incremental_usd=0,
                challenger=ARMS[1], champion=ARMS[0], overall=counts(rows), games=rows,
                formations=split("formation", FAMILIES.values()), factions=split("faction", ("terran", "zerg")),
                terminations=Counter(row["reason"] for row in rows),
                timing={name: timing(samples) for name, samples in times.items()})


def prepare(experiment, revision):
    plan = dict(experiment_id=experiment, seeds=list(FAMILIES), seconds_cap=3600,
                game_cap=2 * len(FAMILIES), incremental_usd=0, allow_retry=False,
                hypothesis="Sentinel wins more games than Balanced across the six public Command formations.",
                suite=IDENTITY, formations=list(FAMILIES.values()), max_turns=CAP, roster=roster()["terran"],
                **{role: dict(name=name, own=4, replies=4) for role, name in zip(ROLES, ARMS)})
    record = handwritten_arena.freeze(plan, revision)
    conditions = record["frozen_conditions"]
    source = IDENTITY["map_profile"]
    conditions["fixture_or_seed_source"] = record["data_sources"][0]["source_id"] = source
    conditions["execution"]["timing"] = "Complete decisions, reject beyond 5000 ms"
    for role, name in zip(("handwritten_evaluator", "challenger"), ARMS):
        conditions[role]["configuration"] = json.dumps(plan["roster"][name], sort_keys=True)
    record["promotion_gate"].update(gate_version="public-tactical-v1", snapshot=dict(purpose="diagnosis"))
    dataset = dict(source_id=source, pool="development", seeds=plan["seeds"])
    records.check_pools(record, {"datasets": [dataset]}, "diagnosis")
    return record


def finish(root, record, result):
    experiment = record["experiment_id"]
    ended, seconds = handwritten_arena.now(), result["elapsed_seconds"]
    cycle = dict(cycle_id="local", started_at=record["pipeline"]["started_at"], ended_at=ended,
                 elapsed_seconds=seconds, data_volume={"games": len(result["games"])},
                 diagnostics=result["overall"], interim_result="Public tactical diagnostic")
    record["pipeline"].update(ended_at=ended, total_experiment_elapsed_seconds=seconds,
                              candidate_pipeline_elapsed_seconds=0, final_evaluation_elapsed_seconds=seconds,
                              cycles=[cycle])
    reason = "Public tactical formations cannot establish transfer or qualify for promotion."
    record["promotion_gate"].update(state="diagnostic_only", eligibility_assessment={
        "eligible": False, "blocking_reasons": [reason],
        "checks": [dict(check_id="purpose", passed=False, detail=reason)],
        "outcome_checks": [dict(check_id="matched", passed=True, detail="Both seats completed.")],
    })
    files = [f"{name}/play.json" for name in FAMILIES.values()]
    counts = result["overall"]
    record.update(status="completed", evidence_quality="reproducible_raw_output",
                  raw_evidence=[dict(reference=file, description="Mirrored orders and outcomes") for file in files],
                  measurements=[dict(measurement_id="tactical", recorded_at=ended, raw_metrics=result)],
                  interpretation=(f"Sentinel recorded {counts['win']} wins, {counts['loss']} losses, "
                                  f"{counts['draw']} draws and {counts['turn_cap']} unresolved games. {reason}"),
                  next_decision="Review which formations expose missed captures or defensive errors. Keep defaults.")
    # Stage the completed record until all evidence has been read and hashed.
    with tempfile.TemporaryDirectory(dir=root) as temporary:
        _publish(root, Path(temporary), record, result, files)


def _publish(root, staged, record, result, files):
    experiment = record["experiment_id"]
    shutil.copytree(root / "records", staged / "records")
    records.write_record(staged, record)
    with (staged / "report.json").open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    path = f"records/{experiment}.json"
    digests = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
               for folder, names in [(root, files), (staged, [path, "report.json"])] for name in names}
    evidence = dict(evidence_manifest_schema_version=1, experiment_id=experiment, immutable=True,
                    source_run=dict(record=path, attempt=result["attempt"]), digests_sha256=digests,
                    frozen_provenance=record["frozen_conditions"], normalized_metrics=result)
    (staged / "evidence").mkdir()
    with (staged / "evidence" / f"{experiment}.json").open("x") as stream:
        json.dump(evidence, stream, indent=2, sort_keys=True, allow_nan=False)
    for name in ("evidence", "catalog.json", f"views/{experiment}.md", path, "report.json"):
        (staged / name).replace(root / name)


def run(root, godot, suite, admission, revision_source=clean_revision):
    experiment = f"exp-tactical-six-{uuid4().hex}"
    attempt = experiment + ":1"
    started = time.monotonic()
    deadline = started + 3597
    games, pairs, failed, reserved = 0, [], True, False

    def timeout(*_):
        raise TimeoutError("tactical deadline")

    def bound_remaining():
        signal.signal(signal.SIGALRM, timeout)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timeout()
        signal.setitimer(signal.ITIMER_REAL, remaining)

    def poll(*_):
        reason = admission.poll(attempt, games=games)
        if reason and reason != "attempt_games":
            raise ValueError(reason)
        if time.monotonic() >= deadline:
            timeout()

    previous = signal.signal(signal.SIGALRM, timeout)
    try:
        bound_remaining()
        revision = revision_source()
        root.mkdir(mode=0o700, parents=True)
        state = admission.controller.status()
        if state.get("simulation") or state.get("schedule"):
            raise ValueError("expected supervised local ledger")
        record = prepare(experiment, revision)
        records.start_experiment(root, record)
        admission.reserve(Request(experiment, attempt, 3600, 12, 0))
        reserved = True
        record["status"] = "in_progress"
        records.write_record(root, record)
        with (root / "process.log").open("x") as log:
            for seed, name in FAMILIES.items():
                poll()
                folder = root / name
                folder.mkdir()
                print("Playing", name, flush=True)
                # Charge both seats on launch even if the pair is interrupted.
                games += 2
                signal.signal(signal.SIGALRM, poll)
                signal.setitimer(signal.ITIMER_REAL, 3, 3)
                pairs.append(suite.play_pair(folder, godot, revision, seed, deadline - time.monotonic(), log))
                bound_remaining()
                log.flush()
        result = report(pairs, revision)
        if revision_source() != revision:
            raise ValueError("source changed during benchmark")
        poll()
        result.update(attempt=attempt, elapsed_seconds=time.monotonic() - started)
        finish(root, record, result)
        failed = False
    except BaseException as error:
        signal.setitimer(signal.ITIMER_REAL, 0)
        if reserved and json.loads((root / "records" / f"{experiment}.json").read_bytes())["status"] != "completed":
            records.invalidate_experiment(root, experiment, f"Tactical run stopped: {type(error).__name__}")
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        seconds = max(1, math.ceil(time.monotonic() - started))
        if reserved:
            admission.finish(attempt, seconds=seconds, games=games, failed=failed or seconds > 3600,
                             settle_overrun=True)
        if seconds > 3600:
            timeout()
    return result


def verify(root, godot, suite, revision_source=clean_revision):
    saved = json.loads((root / "report.json").read_text())
    revision = revision_source()
    if saved["revision"] != revision:
        raise ValueError("replay requires the recorded revision")
    pairs = [suite.replay_saved(root / name, godot, revision, 60, sys.stderr) for name in FAMILIES.values()]
    rebuilt = report(pairs, revision)
    # Wall time and ledger identifier cannot be reconstructed from orders.
    for field in ("elapsed_seconds", "attempt"):
        saved.pop(field)
    if saved != rebuilt or revision_source() != revision:
        raise ValueError("replayed results differ")
    return rebuilt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--godot", default="godot")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--authorize-local-run", action="store_true", help="Only after approval for 12 local games")
    action.add_argument("--verify", action="store_true", help="Replay saved orders without planning")
    args = parser.parse_args(argv)
    root = args.artifact_dir.resolve()
    if root.is_relative_to(PROJECT.parent):
        raise ValueError("use an artifact directory outside the checkout")
    suite = TacticalSuite()
    if args.verify:
        result = verify(root, args.godot, suite)
    else:
        result = run(root, args.godot, suite, shared_admission(root))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
