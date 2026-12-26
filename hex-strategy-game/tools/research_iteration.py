"""Local, diagnostic research decisions. No dispatch or promotion."""
import json
import re
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from math import sqrt
from pathlib import Path

import weakness_report
from research_evidence import policy
from research_resources import budget_summary
from research_execution import ROOT, digest, encode, match

STAGES = dict(smoke=(16, 32), development=(64, 128), screening=(256, 512), validation=(1000, 2000))
TARGETS = dict(weakness=40, exploration=20, validation=20, exploit=10, regression=10)


def registry_for(plan):
    spec = plan["iteration"]
    stage = spec["stage"]
    low, high = STAGES[stage]
    if (plan["record"]["experiment_id"] == "exp-t20-screen" or not low <= plan["budget"]["games"] <= high
            or (stage == "validation") != (plan["pool"] == "validation")
            or spec["activity"] not in TARGETS or plan["metric"] != "match_score"
            or not all(re.fullmatch("[a-z][a-z0-9_-]{0,63}", spec[k])
                       for k in ("control", "direction", "approach"))):
        raise ValueError("Invalid iteration stage, budget or question")
    frozen = plan["record"]["frozen_conditions"]
    seeds = frozen["seeds"]
    if (len(seeds) * 2 != plan["budget"]["games"] or len(set(seeds)) != len(seeds)
            or any(type(seed) is not int for seed in seeds) or plan["allow_retry"]
            or frozen["execution"]["decision_time_budget_ms"] != 5000
            or frozen["rules_version"] != plan["control_revision"][4:]):
        raise ValueError("Require distinct paired openings, fixed rules, latency and no retries")
    source = frozen["fixture_or_seed_source"]
    known = json.loads(Path(__file__).with_name("known_datasets.json").read_text())["datasets"]
    dataset = next((d for d in known if d["source_id"] == source), None)
    if dataset and (stage == "validation" or not set(seeds) <= set(dataset["seeds"])):
        raise ValueError("Inspected or unregistered cases")
    extra = [] if dataset else [dict(source_id=source, pool=plan["pool"], seeds=seeds)]
    match(plan, registry=dict(datasets=extra))
    return dict(datasets=extra)


def validate(plan):
    registry_for(plan)
    spec = plan["iteration"]
    exception = spec.get("exception")
    if exception is not None:
        key = {"targeted": "min_captures_prevented", "efficiency": "min_savings_ms"}.get(exception)
        if key is None or type(spec.get(key)) is not int or spec[key] < 1:
            raise ValueError("Declare an exception threshold")
    target = spec["target_pp"]
    if (type(target) not in (int, float) or not 0 <= target <= 100
            or (target < 2 and spec.get("exception") not in ("targeted", "efficiency"))):
        raise ValueError("Declare a targeted or efficiency exception below two points")


def history(state, direction):
    return [e["decision"] for e in state["events"]
            if e["action"] == "iteration" and e["decision"]["direction"] == direction]


def required_text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 1000


def candidate(plan):
    frozen = plan["record"]["frozen_conditions"]
    spec = plan["iteration"]
    return dict({k: frozen[k] for k in ("challenger", "code_revision", "rules_version", "execution")},
                criteria={k: spec.get(k) for k in ("target_pp", "exception", "min_savings_ms", "min_captures_prevented")})


def protect_validation(state, plan):
    if plan["pool"] != "development":
        return
    reviewed = set()
    for event in state["events"]:
        if event["action"] == "iteration" and event["decision"]["stage"] == "validation":
            trial = event["experiment_id"]
            reviewed.update((trial, state["experiments"][trial]["plan"]["iteration"]["control"]))
    current = plan["record"]["frozen_conditions"]
    for exp, item in state["experiments"].items():
        if exp in reviewed or item["plan"]["pool"] != "validation":
            continue
        frozen = item["plan"]["record"]["frozen_conditions"]
        if (current["fixture_or_seed_source"] == frozen["fixture_or_seed_source"]
                or set(current.get("seeds", [])).intersection(frozen.get("seeds", []))):
            raise ValueError("Openings reserved for pending validation")


def freeze(state, plan):
    spec = plan["iteration"]
    control = state["experiments"].get(spec["control"])
    if not control:
        raise ValueError("Unknown control")
    prior = history(state, spec["direction"])
    if prior:
        last = prior[-1]
        if spec.get("predecessor") != last["link"]:
            raise ValueError("Link the latest predecessor in this direction")
        failures = last["unsuccessful"]
        if failures >= 10:
            raise ValueError("Direction paused")
        if failures >= 3 and not required_text(spec.get("reassessment")):
            raise ValueError("Record a reassessment")
        if failures >= 5 and spec["approach"] == last["approach"]:
            raise ValueError("Change approach")
        for index, d in enumerate(prior):
            if d["outcome"] not in ("negative", "rejected"):
                continue
            if (d["approach"] == spec["approach"] or
                    d["hypothesis"].casefold() == plan["record"]["hypothesis"].strip().casefold()):
                if not any(x["evidence"] and spec.get("new_evidence") == x["link"] and set(x["evidence"]).isdisjoint(d["evidence"])
                           for x in prior[index+1:]):
                    raise ValueError("Rejected approach requires new measured evidence")
    elif "predecessor" in spec:
        raise ValueError("Unknown predecessor")
    stage = spec["stage"]
    if stage != "smoke":
        required = dict(development="smoke", screening="development", validation="screening")[stage]
        if prior and stage == "validation" and last["next_action"] == "independent_check" and last["stage"] == stage:
            required = stage
        if (not prior or last["stage"] != required or last["outcome"] != "gain"
                or last["candidate"] != candidate(plan) or last["approach"] != spec["approach"]):
            raise ValueError("Freeze the winning candidate before advancing")
    for exp, item in state["experiments"].items():
        if exp == spec["control"]:
            continue
        other = item["plan"]
        if other.get("iteration", {}).get("control") == spec["control"]:
            raise ValueError("Control already claimed by another comparison")
        frozen = other["record"]["frozen_conditions"]
        current = plan["record"]["frozen_conditions"]
        overlap = set(current["seeds"]).intersection(frozen.get("seeds", []))
        if stage == "validation" and (current["fixture_or_seed_source"] == frozen["fixture_or_seed_source"] or overlap):
            raise ValueError("Validation cases already used")
        if stage != "smoke" and last["next_action"] == "independent_check" and overlap:
            raise ValueError("Large gains require fresh openings")
        if (other.get("iteration", {}).get("direction") == spec["direction"]
                and not any(e["action"] == "iteration" and e["experiment_id"] == exp for e in state["events"])):
            raise ValueError("Review the pending comparison first")
    if control["evidence"] or any(e.get("experiment") == spec["control"] for e in state["events"]):
        raise ValueError("Freeze the comparison before play")
    baseline = control["plan"]
    match(baseline, registry=registry_for(plan))
    a, b = [p["record"]["frozen_conditions"] for p in (baseline, plan)]
    settings = [policy(json.loads(f["challenger"]["configuration"])) for f in (a, b)]
    work = [(s["own"], s["replies"], "selective_depth" in s["flags"]) for s in settings]
    if (work[0] != work[1] or baseline["allow_retry"]
            or "iteration" in baseline or a["code_revision"] != plan["control_revision"]
            or any(plan[k] != baseline[k] for k in ("opponents", "pool", "control_revision", "budget", "stop_points"))
            or any(a[k] != b[k] for k in ("rules_version", "execution", "seeds", "fixture_or_seed_source",
                                           "handwritten_evaluator"))):
        raise ValueError("Control conditions do not match")


def t20(folder):
    pairs = [(folder / f"exp-t20-{name}-control", folder / f"exp-t20-{name}-selective")
             for name in ("predictive", "rush", "retreat", "balanced")]
    report = weakness_report.report(pairs)
    refs = []
    for pair in pairs:
        for path in pair:
            manifest = ROOT / "docs/ai/t20/evidence" / (path.name + ".json")
            refs.append(path.name + ":" + digest(manifest.read_bytes()))
    return report, refs


def paired_error(left, right):
    points = dict(challenger=100, draw=50, champion=0)
    openings = defaultdict(list)
    for a, b in zip(left, right):
        x, y = (points.get(g["winner_agent"]) for g in (a, b))
        if x is not None and y is not None:
            openings[a["scenario_seed"]].append(y - x)
    values = [statistics.mean(v) for v in openings.values()]
    n = len(values)
    return dict(openings=n, se_pp=statistics.stdev(values) / sqrt(n) if n >= 2 else None)


def measured(controller, state, review, identity):
    item = state["experiments"][identity]
    plan = item["plan"]
    spec = plan["iteration"]
    arms = spec["control"], identity
    report = weakness_report.report([arms], controller, review["findings"])
    if review["regression_review"] == "Failed":
        report["blocks"].append("regression_failed")
    if not required_text(review["tradeoffs"]) or review["regression_review"] not in ("Passed", "Failed"):
        raise ValueError("Review regressions and trade-offs")
    if any(row["investigate"] for group in ("family", "faction") for row in report[group].values()):
        report["blocks"].append("investigate_decline")
    reviews = review["replays"]
    if (not isinstance(reviews, dict) or set(reviews) != {x["trial"][1] for x in report["new_losses"]}
            or not all(required_text(v) for v in reviews.values())):
        raise ValueError("Review each new loss by replay ID")
    refs, games = [], []
    for arm in arms:
        run = controller.report(arm)
        source = state["experiments"][arm]
        sha = run["sha256"]
        frozen = source["plan"]["record"]["frozen_conditions"]
        if (not re.fullmatch("[0-9a-f]{64}", sha) or "arena:" + sha not in source["evidence"]
                or run["record"]["frozen_conditions"] != frozen
                or [(g["scenario_seed"], g["challenger_group"]) for g in run["games"]] !=
                   [(s, side) for s in frozen["seeds"] for side in ("terran", "zerg")]):
            raise ValueError("Unlinked or inconsistent Arena evidence")
        refs.append(source["attempt_id"] + ":" + sha)
        games.append(run["games"])
    return report, refs, spec, paired_error(*games)


def classify(report, spec, error):
    overall = report["overall"]
    delta = overall["delta_pp"]
    if set(report["blocks"]) - {"investigate_decline"}:
        return "rejected"
    se = error["se_pp"]
    if delta is None or se is None or any(overall[arm]["unresolved"] for arm in ("control", "trial")):
        return "inconclusive"
    if delta < 0:
        return "negative"
    if "exception" in spec:
        field, threshold = {"efficiency": ("p95_ms", "min_savings_ms"),
                            "targeted": ("captures_conceded", "min_captures_prevented")}[spec["exception"]]
        measures = report["measures"]
        if measures["control"][field] - measures["trial"][field] < spec[threshold]:
            report["blocks"].append("exception_not_met")
    if report["blocks"] or delta < spec["target_pp"] or delta <= 1.96 * se:
        return "inconclusive"
    return "gain"


def recommend(state, decision, stage, topic, rate):
    remaining = budget_summary(state["events"], datetime.now(timezone.utc))
    usage = dict.fromkeys(TARGETS, 0)
    reservations = {}
    for event in state["events"]:
        if event["action"] == "reserve" and event["day"] == remaining["day"]:
            reservations[event["attempt"]] = event
        elif event["action"] == "finish" and event["attempt"] in reservations:
            reservations[event["attempt"]] = dict(reservations[event["attempt"]], games=event["games"])
    for row in reservations.values():
        item = state["experiments"].get(row["experiment"])
        if item and "iteration" in item["plan"]:
            usage[item["plan"]["iteration"]["activity"]] += row["games"]
    decision["activity_targets"] = TARGETS
    decision["activity_games"] = usage
    activity = max(TARGETS, key=lambda a: TARGETS[a] * max(1, sum(usage.values())) / 100 - usage[a])
    games = STAGES[stage][0]
    seconds = min(3600, remaining["seconds"]["remaining"] // 2)
    if state["mode"] in ("stopped", "paused"):
        decision["blocks"].append(state["mode"])
    elif games * 2 > remaining["games"]["remaining"]:
        decision["blocks"].append("daily_games")
    elif seconds < games * rate:
        decision["blocks"].append("daily_seconds" if seconds < 3600 else "recalibrate")
    elif decision["next_action"] != "pause_direction":
        return dict(question=topic, stage=stage, activity="validation" if stage == "validation" else activity,
                    games=games, compute_seconds=seconds, usd=0)


def previous(state, identity, key):
    for event in state["events"]:
        if event["action"] == "iteration" and event["experiment_id"] == identity:
            if event["review_sha256"] != key:
                raise ValueError("Already reviewed")
            return event["decision"]


def finalize_failed(controller, review):
    """Close the comparison only after an arm failed and neither arm is active."""
    from research_resources import _Ledger
    identity = review["trial"]
    key = digest(encode(review))
    with controller.locked_status() as state:
        if prior := previous(state, identity, key):
            return prior
        item = state["experiments"][identity]
        plan = item["plan"]
        spec = plan["iteration"]
        arms = [spec["control"], identity]
        ledger = _Ledger(state["events"], datetime.now(timezone.utc))
        blocks = []
        for arm, exp in zip(("control", "trial"), arms):
            row = ledger.rows.get(state["experiments"][exp]["attempt_id"])
            if row:
                if "failed" not in row or row["experiment"] != exp:
                    raise ValueError("Settle both attempts before finalization")
                if row["failed"]:
                    blocks.append(arm + "_failed")
        if not blocks:
            raise ValueError("Expected a failed or stopped attempt")
        prior = history(state, spec["direction"])
        failures = (prior[-1]["unsuccessful"] if prior else 0) + 1
        action = plateau_action(failures, "diagnose")
        decision = dict(hypothesis=plan["record"]["hypothesis"], unsuccessful=failures,
                        direction=spec["direction"], approach=spec["approach"], stage=spec["stage"],
                        outcome="inconclusive", maturity="Experimental", blocks=blocks,
                        next_action=action, recommendation=None, owner_review=False, promotion_ready=False,
                        evidence=[], uncertainty=None, overall=None, closed_arms=arms,
                        predecessor=spec.get("predecessor"))
        if spec["stage"] == "validation":
            decision["retired_to_development"] = plan["record"]["frozen_conditions"]["seeds"]
        decision["link"] = identity + ":" + digest(encode(decision))
        state._append("iteration", "Inconclusive after failed execution", experiment_id=identity,
                      attempt_id=item["attempt_id"], review_sha256=key, decision=decision)
        return decision


def plateau_action(failures, default):
    if failures >= 10:
        return "pause_direction"
    if failures >= 5:
        return "change_approach"
    if failures >= 3:
        return "reassess"
    return default


def iterate(controller, review):
    if set(review) == {"trial", "finalize_failed"} and review["finalize_failed"] is True:
        return finalize_failed(controller, review)
    historical = "t20_screen" in review
    expected = {"t20_screen"} if historical else {"trial", "findings", "replays", "tradeoffs", "regression_review"}
    if set(review) != expected:
        raise ValueError("Expected only review fields")
    identity = "exp-t20-screen" if historical else review["trial"]
    key = digest(encode({k: v for k, v in review.items() if k != "t20_screen"}))
    snapshot = controller.status()
    if prior := previous(snapshot, identity, key):
        return prior
    if historical:
        report, refs = t20(Path(review["t20_screen"]))
        spec = dict(direction="selective_depth", approach="selective_depth", stage="screening", activity="weakness")
        report["blocks"].extend(["unequal_work", "historical_screen"])
        error = None
        control, trial = (report["overall"][arm]["caps_as_losses"] for arm in ("control", "trial"))
        outcome = "negative" if trial < control else "inconclusive"
        attempt = identity + ":1"
    else:
        report, refs, spec, error = measured(controller, snapshot, review, identity)
        outcome = classify(report, spec, error)
        attempt = snapshot["experiments"][identity]["attempt_id"]
    with controller.locked_status() as state:
        if prior := previous(state, identity, key):
            return prior
        if not historical:
            for arm in (spec["control"], identity):
                if state["experiments"][arm] != snapshot["experiments"][arm]:
                    raise ValueError("Experiment changed during review")
        stage = spec["stage"]
        topic = report["ranking"][0]["hypothesis"] if report["ranking"] else spec["direction"]
        delta = (trial - control) * 100 if historical else report["overall"]["delta_pp"]
        next_stage = "smoke"
        action = "diagnose"
        if outcome == "gain":
            next_stage = dict(smoke="development", development="screening", screening="validation",
                              validation="validation")[stage]
            action = "independent_check" if delta >= 10 else next_stage
        if historical:
            action = "review_replays"
        prior = history(state, spec["direction"])
        failures = 0 if outcome == "gain" else (prior[-1]["unsuccessful"] if prior else 0) + 1
        action = plateau_action(failures, action)
        hypothesis = "Selective depth" if historical else state["experiments"][identity]["plan"]["record"]["hypothesis"]
        decision = dict(hypothesis=hypothesis.strip(), unsuccessful=failures,
                        replays=review.get("replays", {}), direction=spec["direction"],
                        approach=spec["approach"], stage=stage, outcome=outcome,
                        maturity="Experimental", blocks=report["blocks"], next_action=action,
                        owner_review=False, promotion_ready=False, evidence=refs, uncertainty=error, overall=report["overall"],
                        new_losses=[x["trial"] for x in report["new_losses"]],
                        activity=spec["activity"])
        decision["regressions_pp"] = {group: {name: row["delta_pp"] for name, row in report[group].items()
                                             if row["delta_pp"] is not None and row["delta_pp"] < 0}
                                      for group in ("faction", "family", "opponent")}
        rate = 1 if historical else state["experiments"][identity]["plan"]["seconds_per_game"]
        decision["recommendation"] = recommend(state, decision, next_stage, topic, rate)
        if not historical:
            plan = state["experiments"][identity]["plan"]
            decision.update(candidate=candidate(plan), tradeoffs=review["tradeoffs"],
                            regression_review=review["regression_review"], findings=report["blocking_findings"],
                            priority="high" if outcome == "gain" and delta >= 5 else "normal",
                            predecessor=spec.get("predecessor"))
            if outcome == "gain" and stage != "smoke":
                decision["maturity"] = "Promising"
            if stage == "validation":
                decision["retired_to_development"] = plan["record"]["frozen_conditions"]["seeds"]
                if outcome == "gain" and (delta < 10 or prior[-1]["stage"] == stage):
                    decision.update(maturity="Validated", next_action="owner_review",
                                    recommendation=None, owner_review=True)
                    decision["pr_draft"] = dict(
                        title="Review " + hypothesis, candidate=decision["candidate"],
                        evidence=[r for d in prior + [decision] for r in d["evidence"]],
                        gain_pp=delta, uncertainty=error, regressions=review["regression_review"],
                        declines_pp=decision["regressions_pp"],
                        tradeoffs=review["tradeoffs"], rollback="Restore " + plan["control_revision"],
                        instructions="Owner review required. No playable changes or promotion authorized.")
        decision["link"] = identity + ":" + digest(encode(decision))
        reason = f'{stage} {outcome} ({delta} pp). {decision["next_action"]} for {topic}.'
        state._append("iteration", reason, experiment_id=identity, attempt_id=attempt,
                      review_sha256=key, decision=decision)
        return decision
