"""Spatial inputs from GameplayAI observations and ProposalInputs.from_view."""
import re

from proposal_model import distance


def _fields(record, allowed, nested=""):
    if not isinstance(record, dict) or record.keys() - set(allowed.split()):
        raise ValueError("unexpected inference data")
    children = set(nested.split())
    for field in record.keys() & children:
        expected = dict if field in {"command_hexes", "tile_resources", "last_seen", "tracks",
                                    "capabilities", "resources", "unit", "params", "actions",
                                    "area_of_effect"} else list
        if not isinstance(record[field], expected):
            raise ValueError("unexpected inference container")
    for field in record.keys() - children:
        if isinstance(record[field], (list, dict)):
            raise ValueError("expected scalar observation attribute")


def _cell(point):
    if not isinstance(point, list) or len(point) != 2 or any(type(n) is not int for n in point):
        raise ValueError("invalid axial cell")


def _unit(unit):
    _fields(unit, "unit_id cell def_path health max_health energy max_energy is_active effects", "cell effects")
    if "cell" in unit:
        _cell(unit["cell"])
    for effect in unit.get("effects", []):
        _fields(effect, "kind duration params pending_first_tick", "params")
        _fields(effect.get("params", {}), "heal_per_turn")


def _validate(state, inputs, turn):
    # Tactical-only schema. Never forward full trace rows, teacher work or outcomes.
    _fields(state, "observer_group hex_radius command_hexes tile_resources groups last_seen "
                   "turn_number tracks public_enemies", "command_hexes tile_resources groups last_seen tracks public_enemies")
    _fields(inputs, "capabilities legal_actions", "capabilities legal_actions")
    if type(turn) is not int or turn < 1 or state.get("turn_number", turn) != turn:
        raise ValueError("invalid observation turn")
    _fields(state.get("tile_resources", {}), "")
    _fields(state["command_hexes"], "terran zerg", "terran zerg")
    for command in state["command_hexes"].values():
        _cell(command)
    own_ids = set()
    present = set()
    for group in state["groups"]:
        _fields(group, "name units resources", "units resources")
        _fields(group.get("resources", {}), "")
        for unit in group["units"]:
            _unit(unit)
            if str(unit["unit_id"]) in present:
                raise ValueError("duplicate observed unit")
            present.add(str(unit["unit_id"]))
            if group["name"] == state["observer_group"]:
                own_ids.add(str(unit["unit_id"]))
    for enemy in state.get("public_enemies", []):
        _fields(enemy, "unit_id def_path cell", "cell")
        _unit(enemy)
    for uid, seen in state["last_seen"].items():
        _fields(seen, "unit turn", "unit")
        _unit(seen["unit"])
        if str(seen["unit"]["unit_id"]) != uid or not 1 <= seen["turn"] <= turn:
            raise ValueError("invalid sighting")
        if seen["turn"] == turn and seen["unit"] not in [
                u for g in state["groups"] if g["name"] != state["observer_group"] for u in g["units"]]:
            raise ValueError("unobserved current sighting")
    for uid, track in state.get("tracks", {}).items():
        _fields(track, "age turn unit cells", "unit cells")
        _unit(track["unit"])
        if (str(track["unit"]["unit_id"]) != uid or uid in present
                or track["turn"] != turn or not 0 <= track["age"] < turn):
            raise ValueError("invalid track")
    if inputs["capabilities"].keys() != present:
        raise ValueError("capabilities must match observed units")
    for capability in inputs["capabilities"].values():
        _fields(capability, "actions sight_range", "actions")
        for key, action in capability["actions"].items():
            _fields(action, "key type name min_range max_range color energy_consumption damage "
                            "area_of_effect pattern stun_duration heal_amount recharge self_damage "
                            "allowed_resource_types tile_resource_depletion required_group_resources "
                            "spawn_self_damage_amount spawn_unit", "area_of_effect allowed_resource_types required_group_resources")
            if action["key"] != key:
                raise ValueError("inconsistent action config")
            _fields(action.get("area_of_effect", {}), "directions distance", "directions")
            if any(type(d) is not int for d in action.get("area_of_effect", {}).get("directions", [])):
                raise ValueError("invalid direction")
            if any(not isinstance(r, str) for r in action.get("allowed_resource_types", [])):
                raise ValueError("invalid resource")
            for resource in action.get("required_group_resources", []):
                _fields(resource, "amount type")
    for action in inputs["legal_actions"]:
        _fields(action, "unit_id action_key end_point path", "path end_point")
        uid = str(action["unit_id"])
        if uid not in own_ids or action["action_key"] not in inputs["capabilities"][uid]["actions"]:
            raise ValueError("unexpected legal action")
        _cell(action["end_point"])
        for point in action["path"]:
            _cell(point)


def project(state, inputs, turn):
    """Accept tactical_training.verify_pair row state, inputs and source.turn.

    For live parity serialize GameplayAI.plan_turn observation and
    proposal_inputs.gd from_view for the same seat. Reconstruct through
    GameplayAI.observe from turn one, matching hidden_memory settings.
    Verify provenance and replay equality upstream before calling this
    projection. Missing cells are off-board. Possible locations come only
    from the planner's tracks, independently of confirmed occupancy.
    """
    _validate(state, inputs, turn)
    radius = state["hex_radius"]
    axes = range(-radius, radius + 1)
    units = [u for group in state["groups"] for u in group["units"]]
    own, = (g for g in state["groups"] if g["name"] == state["observer_group"])
    sight = [(u["cell"], inputs["capabilities"][str(u["unit_id"])]["sight_range"])
             for u in own["units"]]
    # HexGrid disables fog when no observer provides positive sight.
    sight = [(origin, span) for origin, span in sight if span > 0]
    cells = {}
    for q in axes:
        for r in axes:
            if abs(q + r) <= radius:
                visible = not sight or any(distance((q, r), origin) <= span for origin, span in sight)
                cells[q, r] = "empty" if visible else "unseen"
    for unit in units:
        cell = tuple(unit["cell"])
        if cells.get(cell) not in ("empty", "occupied"):
            raise ValueError("invalid or hidden occupant")
        cells[cell] = "occupied"
    sightings = {int(uid): turn - seen["turn"] for uid, seen in state["last_seen"].items()}
    possible = {}
    for uid, track in state.get("tracks", {}).items():
        locations = []
        for raw in track["cells"]:
            # Godot JSON serializes HiddenMemory's Vector2i as "(q, r)".
            match = re.fullmatch(r"\((-?\d+), (-?\d+)\)", raw)
            if not match:
                raise ValueError("invalid memory location")
            cell = tuple(map(int, match.groups()))
            if cells.get(cell) != "unseen":
                raise ValueError("track outside fog")
            locations.append(cell)
        possible[int(uid)] = locations
    return dict(state=state, inputs=inputs, cells=cells, sightings=sightings, possible=possible)
