"""Development diagnostics for matched policy plus value versus policy alone."""
from collections import Counter
from random import Random
from statistics import fmean

from economy_transfer import SIDES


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
    defense = dict(learned=Counter(), control=Counter())
    for row in rows:
        opening = openings.setdefault(row["seed"], {})
        side = row["sentinel"]
        opening[side] = row
        for event in row["command"]["events"]:
            arm = "learned" if event["defender"] == side else "control"
            defense[arm][event["result"]] += 1
    for seed, games in openings.items():
        if set(games) != set(SIDES):
            raise ValueError("incomplete opening")
        for defender in SIDES:
            def observed(learned, outcome):
                return any(event["defender"] == defender and event["result"] == outcome
                           for side, row in games.items() if (side == defender) == learned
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

    for counts in defense.values():
        counts["opportunities"] = counts["killed"] + counts["held"] + counts["departed"]
    return dict(primary=interval(.5), caps_as_losses=interval(0), critical_reviews=reviews, defense=defense)
