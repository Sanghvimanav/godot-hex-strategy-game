"""One supervised fixed-root generation comparison. Private data only."""
from collections import Counter
import time

from economy_transfer import CAP, SIDES
from full_game_dev import digest
from spatial_observation import project
from tactical_audit import decision_id
from tactical_openings import reserve

ARMS = ("reference", "explore", "narrow")


def _example(item, side, turn, request):
    state, inputs, team = item["state"], item["inputs"], item["target"]
    project(state, inputs, turn)
    legal = inputs["legal_actions"]
    actors = {a["unit_id"] for a in legal}
    for orders in (team, item["played"]):
        if (state["observer_group"] != side or len(orders) != len(actors)
                or {a["unit_id"] for a in orders} != actors or any(a not in legal for a in orders)):
            raise ValueError("illegal or incomplete generation target")
    proposal = dict(selected_rank=0, plans=[dict(actions=team)])
    row = dict(state=state, inputs=inputs, turn=turn, labels=dict(proposal=proposal),
               source=dict(perspective_group=side, seed=request["seed"], arm=request["arm"], turn=turn))
    return dict(row, row_id=decision_id(row))


def compare(seeds, reservation, run, *, include_narrow=True):
    """run(request, replay) launches a fresh supervised Godot process each time.

    Abort on the first failure. Charge failures through the caller's controller.
    Never mix the narrow teacher into the full-root corpus.
    """
    arms = ARMS if include_narrow else ("reference", "explore")
    cases = reserve(seeds, [])
    for case in cases:
        reservation.require("training", case["initial"])
    if not cases:
        raise ValueError("no training openings")
    examples = {arm: {} for arm in arms}
    positions = {arm: {} for arm in arms}
    elapsed = Counter()
    terminations = {arm: Counter() for arm in arms}
    simulations = Counter()
    alternatives = Counter()
    for case in cases:
        cells = [u["cell"] for u in case["initial"]["groups"][0]["units"]]
        for arm in arms:
            start = time.monotonic()
            request = dict(seed=case["seed"], cells=cells, arm=arm)
            trace = run(request, False)
            if (trace["request"] != request or trace["initial"] != case["initial"]
                    or digest(trace) != digest(run(request, True))):
                raise ValueError("generation replay mismatch")
            history = trace["history"]
            if not 1 <= len(history) <= CAP or (trace["termination"] == "turn_limit" and len(history) != CAP):
                raise ValueError("incomplete generation")
            terminations[arm][trace["termination"]] += 1
            if arm == "reference":
                baseline = history
            diverged = False
            for turn, event in enumerate(history, 1):
                for side in SIDES:
                    item = event[side]
                    row = _example(item, side, turn, request)
                    simulations[arm] += item["simulations"]
                    alternatives[arm] += item["played"] != item["target"]
                    if not item["target"]:
                        continue
                    key = row["row_id"]
                    context = digest([row["state"], row["inputs"]])
                    positions[arm][context] = key
                    if arm != "explore" or diverged:
                        examples[arm].setdefault(key, row)
                if turn <= len(baseline) and event["after"] != baseline[turn-1]["after"]:
                    diverged = True
            elapsed[arm] += time.monotonic() - start

    report = {}
    for arm in arms:
        common = positions[arm].keys() & positions["reference"].keys()
        matched = sum(positions[arm][k] == positions["reference"][k] for k in common)
        by_side = Counter(r["source"]["perspective_group"] for r in examples[arm].values())
        count = len(examples[arm])
        hours = elapsed[arm] / 3600
        report[arm] = dict(
            games=len(cases), failures=0, terminations=dict(terminations[arm]),
            seconds=elapsed[arm], games_per_hour=len(cases)/hours, distinct_per_hour=count/hours,
            simulations=simulations[arm], alternatives=alternatives[arm],
            distinct=count, by_side=dict(by_side), common_positions=len(common), matched_targets=matched,
            additional=len(examples[arm].keys() - examples["reference"].keys()),
            estimated_hours={str(n): n*hours/count if count else None for n in (178, 1000, 5000, 20000)})
    return report, {**examples["explore"], **examples["reference"]}
