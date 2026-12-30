"""Development diagnostics for matched policy plus value versus policy alone."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from random import Random
from statistics import fmean

from economy_transfer import SIDES
import phase2_value


def verify_value_samples(descriptor, games):
    """Check each recorded successor prediction independently of Godot replay."""
    raw = Path(descriptor["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != descriptor["sha256"]:
        raise ValueError("retained value checkpoint changed")
    model = json.loads(raw)
    predictor = phase2_value.predict
    if model["format"] in ("c0_position_value_v1", "c0_spatial_value_v1", "c0_map_value_v1"):
        from c0_value import predict
        predictor = predict
    for game in games:
        for turn in game["history"]:
            trace = turn["value"]
            count = trace["evaluations"]
            if trace["sha256"] != descriptor["sha256"] or type(count) is not int or count < 0:
                raise ValueError("invalid value trace")
            sample = trace["sample"]
            if not count and sample == {}:
                continue
            if (not count or not isinstance(sample, dict)
                    or type(sample.get("prediction")) not in (float, int)
                    or sample["state"]["observer_group"] != game["challenger_group"]
                    or sample["turn"] - turn["turn"] not in (1, 2)):
                raise ValueError("invalid value sample")
            predicted = predictor(model, sample["state"], sample["inputs"], sample["turn"])
            if not math.isclose(predicted, sample["prediction"], rel_tol=1e-6, abs_tol=1e-6):
                raise ValueError("value prediction differs from Python")


def commands(history):
    first, events = {}, []
    for turn in history:
        number = turn["turn"]
        for attacker, defender in (SIDES, SIDES[::-1]):
            def positions(state):
                team, = (g for g in state["groups"] if g["name"] == attacker)
                alive = {u["unit_id"]: u["cell"] for u in team["units"] if u["health"] > 0}
                return alive.keys(), {k for k, cell in alive.items() if cell == state["command_hexes"][defender]}

            _, before = positions(turn["state_before"])
            living, after = positions(turn["state_after"])
            if after:
                first.setdefault(attacker, number)
            if before:
                result = "held" if before & after else "departed" if before & living else "killed"
                events.append(dict(defender=defender, entry=number-1, rush=number-1 <= 5, result=result))
            if number == len(history) and after and not before & after:
                events.append(dict(defender=defender, entry=number, rush=number <= 5, result="censored"))
    arrival = min(first.values(), default=None)
    leaders = [side for side, n in first.items() if n == arrival]
    return dict(first=first, arrival=arrival, leader="both" if len(leaders) == 2 else next(iter(leaders), "none"),
                rush=arrival is not None and arrival <= 5, events=events)


def paired(rows):
    """Resample complete swaps together. A flagged hold requires tactical review."""
    openings, reviews = {}, []
    defense = {arm: Counter(opportunities=0) for arm in ("learned", "control")}
    detail = {arm: {faction: dict(early=Counter(opportunities=0), late=Counter(opportunities=0))
                    for faction in SIDES} for arm in defense}
    for row in rows:
        opening = openings.setdefault(row["seed"], {})
        learned_side = row["sentinel"]
        opening[learned_side] = row
        for event in row["command"]["events"]:
            arm = "learned" if event["defender"] == learned_side else "control"
            period = "early" if event["rush"] else "late"
            for counts in (defense[arm], detail[arm][event["defender"]][period]):
                counts[event["result"]] += 1
                if event["result"] in ("killed", "held", "departed"):
                    counts["opportunities"] += 1
    for seed, games in openings.items():
        if set(games) != set(SIDES):
            raise ValueError("incomplete opening")
        for defender in SIDES:
            def observed(learned, outcome):
                return any(event["defender"] == defender and event["result"] == outcome
                           for learned_side, row in games.items() if (learned_side == defender) == learned
                           for event in row["command"]["events"])
            if observed(True, "held") and observed(False, "killed"):
                reviews.append(dict(seed=seed, defender=defender))

    def interval(cap):
        def points(row):
            if row["reason"] == "turn_limit":
                return cap
            return float(row["winner"] == row["sentinel"]) if row["winner"] else .5

        scores = [fmean(map(points, games.values())) for games in openings.values()]
        if not scores:
            return dict(mean=None, interval=None)
        rng = Random(225)
        means = sorted(fmean(rng.choices(scores, k=len(scores))) for _ in range(10000))
        return dict(mean=fmean(scores), interval=[means[249], means[9749]])

    return dict(primary=interval(.5), caps_as_losses=interval(0), critical_reviews=reviews,
                defense=defense, defense_by_faction=detail)
