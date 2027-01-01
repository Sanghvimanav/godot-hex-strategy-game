"""Offline axial half-turn check for synthetic tactical 3v3 starts."""

FACTIONS = ("terran", "zerg")


def _rotate(cell):
    q, r = cell
    return [-q, -r]


def _distance(cell, command):
    dq, dr = cell[0] - command[0], cell[1] - command[1]
    return max(abs(dq), abs(dr), abs(dq + dr))


def _orientation(state, *, rotate):
    radius = state["hex_radius"]
    commands = state["command_hexes"]
    groups = state["groups"]
    if type(radius) is not int or radius <= 0 or state["tile_resources"] != {}:
        return None
    if set(commands) != set(FACTIONS) or commands["terran"] == commands["zerg"]:
        return None
    if len(groups) != 2 or {group["name"] for group in groups} != set(FACTIONS):
        return None

    def position(cell):
        if len(cell) != 2 or any(type(x) is not int for x in cell):
            raise ValueError("expected an axial cell")
        return _rotate(cell) if rotate else cell

    objectives = {name: position(commands[name]) for name in FACTIONS}
    placements = {}
    for group in groups:
        if group["resources"] != {} or len(group["units"]) != 3:
            return None
        for unit in group["units"]:
            uid, kind = unit["unit_id"], unit["def_path"]
            if type(uid) is not int or uid in placements or not isinstance(kind, str) or not kind:
                return None
            cell = unit["cell"]
            distances = tuple(_distance(cell, commands[name]) for name in FACTIONS)
            placements[uid] = (group["name"], kind, position(cell), distances)
    return radius, objectives, placements


def is_half_turn(first, second):
    """Compare synthetic tactical starts by global unit ID, preserving Command ownership."""
    try:
        expected = _orientation(first, rotate=True)
        return expected is not None and expected == _orientation(second, rotate=False)
    except (KeyError, TypeError, ValueError, IndexError):
        return False
