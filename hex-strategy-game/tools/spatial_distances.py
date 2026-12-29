"""B1. Raw hex distances from an observed position, never simulated outcomes."""
from proposal_model import distance

NAMES = tuple(f"{phase}_{anchor}" for phase in ("before", "after", "target")
              for anchor in ("home", "goal", "defender", "teammate"))


def landing(cell, order):
    return order["end_point"] if order and order["path"] else cell


def features(view, inputs, order, team):
    """Use the proposal decoder's observation, legal order and current team choices.

    Nearest distances use -1 for absence. Defenders stay at observed cells.
    Before uses current teammates. After and target use intended landings.
    """
    side = view["observer_group"]
    own, enemy = sorted(view["groups"], key=lambda group: group["name"] != side)
    uid = order["unit_id"]
    actor = next(u["cell"] for u in own["units"] if u["unit_id"] == uid)
    allies = [u for u in own["units"] if u["unit_id"] != uid]
    choices = {a["unit_id"]: a for a in team}
    current = [u["cell"] for u in allies]
    future = [landing(u["cell"], choices.get(u["unit_id"])) for u in allies]
    commands = view["command_hexes"]

    def at(cell, teammates):
        return [distance(cell, commands[side]), distance(cell, commands[enemy["name"]]),
                min((distance(cell, u["cell"]) for u in enemy["units"]), default=-1),
                min((distance(cell, other) for other in teammates), default=-1)]

    return at(actor, current) + at(landing(actor, order), future) + at(order["end_point"], future)


def explain(row):
    """Explain all legal orders of a verify_pair row with teammates staying put."""
    from spatial_observation import project
    sample = project(row["state"], row["inputs"], row["source"]["turn"])
    return [{"order": order, "distances": dict(zip(
        NAMES, features(sample["state"], sample["inputs"], order, []), strict=True))}
        for order in sample["inputs"]["legal_actions"]]
