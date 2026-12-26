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


def _audit_drill(events, receipts):
    """The interrupted attempt was the final reservation in this specific pilot."""
    attempt = "exp-p140-stop:1"
    terran = "medic_hold-s152162-challenger-terran"
    zerg = "medic_hold-s152162-challenger-zerg"
    start = next(i for i, e in enumerate(events) if e["action"] == "reserve" and e["attempt"] == attempt)
    if any(e["action"] in ("stop", "pause", "resume") for e in events[:start]):
        raise ValueError("Unexpected earlier interruption")

    def milestone(event):
        action = event["action"]
        if action == "recovery":
            if event["attempt_id"] != attempt or event["retry"]:
                raise ValueError("Unexpected drill recovery")
            return event["data"]["kind"]
        if action in ("stop", "resume"):
            return action, event["mode"]
        if action == "usage":
            return action, event["games"]
        if action == "iteration":
            return action, event["experiment_id"], event["decision"]["blocks"]
        return action

    drill = events[start:]
    if [milestone(e) for e in drill] != [
        "reserve", "assigned", ("usage", 1), "artifact", "progress", ("usage", 2),
        ("stop", "stopped"), "finish", ("iteration", "exp-p140-trial-joint-edits", ["stopped"]),
        "interrupted", ("resume", "running"), "acknowledged_failure", ("stop", "stopped"),
    ]:
        raise ValueError("Unexpected interruption sequence")
    assigned, artifact, progress, interrupted, acknowledged = [e["data"] for e in drill if e["action"] == "recovery"]
    if (assigned["games"] != [terran, zerg] or artifact["class"] != "trace"
            or receipts != {terran: artifact["sha256"]} or list(progress["results"]) != [terran]
            or progress["results"][terran]["sha256"] != artifact["sha256"]
            or interrupted["results"] or acknowledged["pending"] != [zerg]):
        raise ValueError("Unexpected interruption evidence")


def audit(controller):
    """Check the closed #140 journal and every replay, without dispatch."""
    from datetime import datetime
    from research_resources import budget_summary

    state = controller.status()
    events = state["events"]
    decisions = [e["decision"] for e in events if e["action"] == "iteration"]
    if state["mode"] != "stopped" or len(decisions) != 2 or allocation(controller) != (66, 3000):
        raise ValueError("Incomplete pilot")
    by_attempt = {}
    active = None
    for event in events:
        action = event["action"]
        if action == "reserve":
            active_id = event["attempt"]
            if active is not None or active_id in by_attempt:
                raise ValueError("Concurrent or duplicate reservation")
            active = active_id
            by_attempt[active] = dict(reserve=event, usage=[])
        if action in ("usage", "finish"):
            if active is None or event["attempt"] != active:
                raise ValueError("Orphan accounting")
            if action == "usage":
                by_attempt[active]["usage"].append(event["games"])
            else:
                by_attempt[active]["finish"] = event
                active = None
    if active is not None or len(by_attempt) != 5:
        raise ValueError("Incomplete accounting")

    arms = {}
    digests = set()
    for exp, item in state["experiments"].items():
        attempt = item["attempt_id"]
        budget = item["plan"]["budget"]
        book = by_attempt[attempt]
        row, finish = book["reserve"], book["finish"]
        drill = exp == "exp-p140-stop"
        if (row["experiment"] != exp or row["incremental_usd"] != 0
                or row["seconds"] != budget["compute_seconds"] or row["games"] != budget["games"]
                or finish["failed"] != drill or finish["games"] != row["games"]
                or finish["seconds"] > row["seconds"] or book["usage"] != list(range(1, row["games"] + 1))):
            raise ValueError("Inconsistent usage")
        run = controller.report(exp)
        ids = [g["game_id"] for g in run["games"]]
        if (len(ids) != finish["games"] - int(drill) or len(set(ids)) != len(ids)
                or run["record"]["status"] != ("invalidated" if drill else "completed")):
            raise ValueError("Missing or duplicate receipt")
        for game in run["games"]:
            controller.replay(exp, game["game_id"])
            if game["replay"] in digests:
                raise ValueError("Duplicate trace")
            digests.add(game["replay"])
        arms[attempt] = dict(manifest=run.get("sha256"), seconds=finish["seconds"], launches=finish["games"],
                             receipts={g["game_id"]: g["replay"] for g in run["games"]})
    _audit_drill(events, arms["exp-p140-stop:1"]["receipts"])
    daily = budget_summary(events, datetime.fromisoformat(events[-1]["at"]))
    return dict(arms=arms, daily=daily, verified=len(digests), outcomes=[d["outcome"] for d in decisions])


if __name__ == "__main__":
    import argparse
    from research_controller import Controller

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Existing private #140 journal directory")
    controller = Controller(parser.parse_args().root)
    try:
        controller.read_snapshot()
        print(json.dumps(audit(controller), indent=2, sort_keys=True))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
