"""Conditional turn bounds for the tactical six. See docs/ai/spatial-timing.md."""
from proposal_model import distance
from spatial_distances import landing

UNKNOWN, IMPOSSIBLE = -2, -1
FIELDS = ("arrival", "hold", "ready", "attack", "intercept")
NAMES = tuple(f"{side}_{field}" for side in ("actor", "enemy") for field in FIELDS)


def _first(values):
    values = list(values)
    if not values:
        return UNKNOWN
    return min((t for t in values if t >= 0), default=IMPOSSIBLE)


def _times(unit, actions, goal, home, targets, order):
    cell = landing(unit["cell"], order)
    speed = max((a["max_range"] for a in actions.values() if a["type"].endswith("move")), default=0)
    delay = max((e["duration"] for e in unit.get("effects", [])
                 if e["kind"] == "Stun" and not e.get("pending_first_tick")), default=0)
    elapsed = 1 if order else delay
    gap = distance(cell, goal)
    if not gap:
        arrival = int(unit["cell"] != goal)
    elif speed:
        arrival = elapsed + (gap + speed - 1) // speed
    else:
        arrival = IMPOSSIBLE

    chosen = order["action_key"] if order else None
    capacity = unit.get("max_energy", 0)
    energy = unit.get("energy", 0) - actions.get(chosen, {}).get("energy_consumption", 0)
    reload = max((-a.get("energy_consumption", 0) for a in actions.values()), default=0)
    ready, attack, intercept = [], [], []
    for key, action in actions.items():
        damaging = action.get("damage", 0) > 0
        if not damaging and not action.get("recharge", 0):
            continue
        passive = action.get("pattern") == "self"
        cost = action.get("energy_consumption", 0) if capacity else 0
        missing = max(0, cost - energy)
        available = cost <= capacity and (not missing or reload > 0)
        rests = (missing + reload - 1) // reload if missing and available else 0
        if key == chosen or passive:
            ready.append(delay + 1)
        elif available:
            ready.append(elapsed + rests + 1)
        if not damaging:
            continue
        for target, results in [(home, intercept)] + [(t, attack) for t in targets]:
            span = distance(cell, target)
            if key == chosen and order["end_point"] == target:
                results.append(1)
            elif passive and span == 0:
                results.append(delay + 1)
            elif available:
                steps = max(0, span - action.get("max_range", 0), action.get("min_range", 0) - span)
                if steps and not speed:
                    continue
                moves = (steps + speed - 1) // speed if steps else 0
                results.append(elapsed + rests + moves + int(not passive))

    return (arrival, arrival + 1 if arrival >= 0 else arrival, min(ready, default=IMPOSSIBLE),
            min(attack, default=IMPOSSIBLE) if targets else UNKNOWN, min(intercept, default=IMPOSSIBLE))


def features(view, inputs, order, team):
    side = view["observer_group"]
    own, enemy = sorted(view["groups"], key=lambda group: group["name"] != side)
    actor = next(u for u in own["units"] if u["unit_id"] == order["unit_id"])

    def times(unit, owner, opposing, choice=None):
        actions = inputs["capabilities"][str(unit["unit_id"])]["actions"]
        commands = view["command_hexes"]
        return _times(unit, actions, commands[owner], commands[opposing],
                      [u["cell"] for u in (enemy if choice else own)["units"]], choice)

    opponents = [times(u, side, enemy["name"]) for u in enemy["units"]]
    return list(times(actor, enemy["name"], side, order)) + [
        _first(row[i] for row in opponents) for i in range(len(FIELDS))]
