"""Visible tactical coverage, in raw counts and HP. No hidden reply inputs."""
from proposal_model import distance

NAMES = ("legal_moves", "active_threats", "possible_active_damage",
         "passive_threats", "possible_passive_damage", "possible_damage",
         "active_support", "passive_support")


def _covers(action, span):
    return action.get("min_range", 0) <= span <= action.get("max_range", 0)


def features(view, inputs, order, team):
    side = view["observer_group"]
    uid = order["unit_id"]
    actor = next(u for g in view["groups"] for u in g["units"] if u["unit_id"] == uid)
    move = inputs["capabilities"][str(uid)]["actions"][order["action_key"]]
    destination = order["end_point"] if order["path"] else actor["cell"]
    moves = sum(1 for a in inputs["legal_actions"] if a["unit_id"] == uid and a["path"])
    values = [moves, 0, 0, 0, 0, 0, 0, 0]
    for group in view["groups"]:
        for unit in group["units"]:
            if unit["unit_id"] == uid:
                continue
            if any(e["kind"] == "Stun" and e["duration"] > 0 and not e.get("pending_first_tick")
                   for e in unit.get("effects", [])):
                continue
            configs = inputs["capabilities"][str(unit["unit_id"])]["actions"].values()
            actions = [a for a in configs if not unit.get("max_energy")
                       or a.get("energy_consumption", 0) <= unit["energy"]]
            active = passive = 0
            for action in actions:
                damage = action.get("damage", 0)
                if not damage:
                    continue
                fast = action["type"] == "fast ability"
                target = actor["cell"] if fast and move["type"] != "fast move" else destination
                span = distance(unit["cell"], target)
                if action.get("pattern") == "self":
                    if not span or any(a["type"] in (("fast move",) if fast else ("fast move", "move"))
                                       and _covers(a, span) for a in actions):
                        passive = max(passive, damage)
                elif _covers(action, span):
                    active = max(active, damage)
            if group["name"] != side:
                values[1] += int(active > 0)
                values[2] += active
                values[3] += int(passive > 0)
                values[4] += passive
                values[5] += max(active, passive)
            else:
                values[6] += int(active > 0)
                values[7] += int(passive > 0)
    return values
