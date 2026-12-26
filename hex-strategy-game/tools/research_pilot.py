"""Supervised #140 development pilot. Preview and verification only."""
from pathlib import Path
import json

from handwritten_arena import identity, now
from research_execution import ROOT, match

SHA = "67cde3afd7fc47f630cf4d7b6538297097784efa"
SOURCE = "arena-v4-other-public-openings"


def plan(exp, seeds, observation, flag=None):
    result = json.loads((ROOT / "docs/ai/research-plan.json").read_text())
    record = result["record"]
    drill = len(seeds) == 1
    change = "Enable " + flag if flag else "Hold unflagged 2x4 search fixed"
    question = ("Interruption preserves completed evidence." if drill else
                (flag + " improves mirrored match score." if flag else "Measure fixed search on both seats."))
    record.update(created_at=now(), experiment_id=exp, hypothesis=question, controlled_change=change,
                  next_decision="Audit receipts before review.")
    record["pipeline"]["started_at"] = record["created_at"]
    record["data_sources"][0]["source_id"] = SOURCE
    frozen = record["frozen_conditions"]
    frozen.update(code_revision="git:" + SHA, rules_version=SHA, fixture_or_seed_source=SOURCE,
                  seeds=seeds, handwritten_evaluator=identity(dict(name="fixed", own=2, replies=4)),
                  challenger=identity(dict(name=flag or "baseline", own=2, replies=4,
                                           flags={flag: True} if flag else {})))
    frozen["execution"]["decision_time_budget_ms"] = 5000
    games = 2 * len(seeds)
    result.update(control_revision="git:" + SHA, opponents=["fixed@git:" + SHA], observation=observation,
                  metric="receipt_retention" if drill else "match_score",
                  success="First receipt survives emergency stop." if drill else
                  "Fully resolved paired gain >=2pp and >1.96 opening SE, no regression blocks.",
                  failure="Missing receipt or retry." if drill else
                  "Reject conduct or timing violations. Investigate >5pp declines. Caps inconclusive, sensitivity as losses.",
                  budget=dict(games=games, compute_seconds=120 if drill else 720, usd=0),
                  seconds_per_game=45, stop_points=[games])
    return result


def preview(controller, predecessor=None):
    seeds = json.loads(Path(__file__).with_name("known_datasets.json").read_text())["datasets"]
    public = next(row["seeds"] for row in seeds if row["source_id"] == SOURCE)
    plans = []
    if predecessor is None:
        plans.append(plan("exp-p140-stop", public[16:17], "Stop after one completion to test recovery."))
        flag, openings = "distinct_threats", public[:8]
        observation = "T20 lost ground against retreat punishment. Test reply diversity at low breadth."
    else:
        flag, openings = "joint_edits", public[8:16]
        observation = ("Reply diversity yielded " + predecessor["outcome"] +
                       ". Test own-plan coordination separately on fresh familiar openings.")
    control = "exp-p140-control-" + flag.replace("_", "-")
    plans.append(plan(control, openings, observation))
    trial = plan(control.replace("control", "trial"), openings, observation, flag)
    trial["iteration"] = dict(control=control, stage="smoke", direction="coordination",
                              approach=flag, activity="weakness", target_pp=2)
    if predecessor:
        trial["iteration"]["predecessor"] = predecessor["link"]
    plans.append(trial)
    for item in plans:
        if predecessor:
            # First 32 seats used 87s including imports. Round up and allow one extra second.
            item["seconds_per_game"] = 4
        controller.dry_run(item)
        match(item)
    return plans


def allocation(controller):
    """Bound *all* queued work, even abandoned or already settled attempts."""
    state = controller.status()
    decisions = [e["decision"] for e in state["events"] if e["action"] == "iteration"]
    plans = preview(controller)
    if decisions:
        plans.extend(preview(controller, decisions[0]))
    expected = {p["record"]["experiment_id"]: p for p in plans}
    games = seconds = 0
    if set(state["experiments"]) != set(expected):
        raise ValueError("Unexpected pilot roster")
    for exp, item in state["experiments"].items():
        plan = expected[exp]
        for record in (plan["record"], item["plan"]["record"]):
            record.pop("created_at")
            record["pipeline"].pop("started_at")
        if plan != item["plan"] or item["attempt_id"] != exp + ":1":
            raise ValueError("Unexpected pilot plan or retry")
        games += plan["budget"]["games"]
        seconds += plan["budget"]["compute_seconds"]
    if games > 66 or seconds > 3000:
        raise ValueError("Pilot budget exceeded")
    return games, seconds
