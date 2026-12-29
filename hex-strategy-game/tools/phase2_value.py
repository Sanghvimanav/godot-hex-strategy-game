"""L01. Learn eventual seat score from observed tactical positions only."""
import math
from statistics import mean
import time

from economy_transfer import SIDES
from full_game_dev import digest
from phase2_data import verified
from proposal_model import distance
from spatial_observation import project

FORMAT = "tactical_position_value_v1"
RECIPE = dict(updates=300, rate=.5, ridge=.01)


def score(trace, side):
    reason = trace["termination"]
    outcome = trace.get("outcome", {})
    winner = outcome.get("winner")
    draw = winner == "" and reason != "turn_limit"
    if (side not in SIDES or outcome.get("termination_reason") != reason
            or outcome.get("draw") is not draw or winner not in (*SIDES, "")
            or reason not in ("elimination", "command_hex_capture", "simultaneous_command_hex_capture", "turn_limit")
            or (reason == "command_hex_capture" and not winner)
            or (reason in ("simultaneous_command_hex_capture", "turn_limit") and winner)):
        raise ValueError("missing or inconsistent final result")
    if reason == "turn_limit":
        return None
    return .5 if draw else float(winner == side)


def _features(state, inputs, turn):
    view = project(state, inputs, turn)["state"]
    side = view["observer_group"]
    own, enemy = sorted(view["groups"], key=lambda g: g["name"] != side)
    x = [1., float(side == "zerg")]
    for team, opponent in ((own, enemy), (enemy, own)):
        units = team["units"]
        goal = view["command_hexes"][opponent["name"]]
        home = view["command_hexes"][team["name"]]
        span = 2 * view["hex_radius"]
        attack = min((distance(u["cell"], goal) for u in units), default=span)
        defense = min((distance(u["cell"], home) for u in units), default=span)
        x.extend((len(units)/3, sum(u["health"] for u in units)/9,
                  attack/span, defense/span, float(attack == 0)))
    return x


def _probability(weights, x):
    return 1 / (1 + math.exp(-sum(w*v for w, v in zip(weights, x, strict=True))))


def predict(checkpoint, state, inputs, turn):
    if checkpoint["format"] != FORMAT:
        raise ValueError("invalid position checkpoint")
    return _probability(checkpoint["weights"], _features(state, inputs, turn))


def _examples(traces):
    rows = []
    for trace in traces:
        for side in SIDES:
            target = score(trace, side)
            if target is None:
                continue
            for turn, event in enumerate(trace["history"], 1):
                seat = event[side]
                rows.append((side, _features(seat["state"], seat["inputs"], turn), target))
    if not rows:
        raise ValueError("no resolved games")
    return rows


def _metrics(pairs):
    buckets = [[] for _ in range(10)]
    for prediction, actual in pairs:
        buckets[min(9, int(prediction * 10))].append((prediction, actual))
    bins = []
    gap = 0.
    for bucket in buckets:
        prediction = mean(p for p, _ in bucket) if bucket else None
        actual = mean(y for _, y in bucket) if bucket else None
        bins.append(dict(count=len(bucket), prediction=prediction, actual=actual))
        if bucket:
            gap += len(bucket) * abs(prediction - actual)
    return dict(mse=mean((p-y)**2 for p, y in pairs), mae=mean(abs(p-y) for p, y in pairs),
                ece=gap/len(pairs), bins=bins)


def _evaluate(rows, predict_row):
    by_side = {side: [] for side in SIDES}
    for side, x, target in rows:
        by_side[side].append((predict_row(side, x), target))
    by_side["overall"] = by_side["terran"] + by_side["zerg"]
    return {name: _metrics(pairs) for name, pairs in by_side.items()}


def _summary(traces, rows):
    return dict(games=len(traces), examples=len(rows), sha256=digest(traces),
                draws=sum(t["outcome"]["draw"] for t in traces),
                caps=sum(t["termination"] == "turn_limit" for t in traces))


def fit(train, held, reservation):
    start = time.monotonic()
    train, held = verified(train, held, reservation)
    rows = _examples(train)
    test = _examples(held)
    weights = [0.] * len(rows[0][1])
    for _ in range(RECIPE["updates"]):
        gradient = [0.] * len(weights)
        for _, x, target in rows:
            error = _probability(weights, x) - target
            for i, v in enumerate(x):
                gradient[i] += error * v
        for i, w in enumerate(weights):
            penalty = RECIPE["ridge"] * w if i else 0
            weights[i] -= RECIPE["rate"] * (gradient[i]/len(rows) + penalty)
    checkpoint = dict(format=FORMAT, recipe=RECIPE.copy(), train_sha256=digest(train), weights=weights)
    prior = {side: mean(y for s, _, y in rows if s == side) for side in SIDES}
    report = dict(checkpoint_sha256=digest(checkpoint), train=_summary(train, rows), held=_summary(held, test),
                  train_faction_mean=prior, baseline=_evaluate(test, lambda side, x: prior[side]),
                  value=_evaluate(test, lambda side, x: _probability(weights, x)))
    report["seconds"] = time.monotonic() - start
    return checkpoint, report
