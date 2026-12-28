extends RefCounted

const View = preload("res://src/battle/player_turn_view.gd")
const SCOUT := "res://src/unit/definitions/scout.tres"
const MOUNTAIN := "res://src/unit/definitions/mountain.tres"


static func run_all(tests: Node) -> bool:
	return _spawn_identity(tests) and _unseen_shot(tests) and _moving_sight(tests) and _round_trip(tests) and _summary(tests) and _reentry(tests)


static func _shot(uid: int, x: int) -> TurnResult:
	var state := {"groups": [
		{"name": "red", "resources": {"people": uid}, "units": [
			{"unit_id": uid, "def_path": SCOUT, "cell": [x, 0], "health": 2}]},
		{"name": "blue", "units": [
			{"unit_id": 1, "def_path": MOUNTAIN, "cell": [0, 0], "health": 2,
				"effects": [{"kind": "HealOverTime", "duration": 2, "params": {"heal_per_turn": 1, "source_id": uid}}]}]},
	]}
	return MatchSession.new(state, "game", "first").submit({"red": [
		{"unit_id": uid, "action_key": "attack_ray", "path": [], "end_point": [0, 0]}
	]})


static func _unseen_shot(tests: Node) -> bool:
	var result := _shot(893, 2)
	var blue := View.prepare(result, "blue")
	var other := View.prepare(_shot(894, -2), "blue")
	var red := View.prepare(result, "red")
	if blue.is_empty() or JSON.stringify(blue) != JSON.stringify(other):
		tests._fail("Different hidden shooters must yield identical victim views")
		return false
	var phase: Dictionary = blue.phases[3]
	if phase.actions != [] or phase.hits != [{"target_id": 1, "cell": [0, 0], "kind": "damage", "amount": 1}] \
			or phase.totals[1].damage != 1 or phase.unit_changes[1].after.health != 1 \
			or red.phases[3].hits[0].source_id != 893 or red.phases[3].actions[0].origin != [2, 0]:
		tests._fail("Both players witness the impact but only the shooter sees its origin")
		return false
	tests._pass("Unseen shot")
	return true


static func _chase(destination: Array) -> TurnResult:
	var state := {"groups": [
		{"name": "red", "units": [
			{"unit_id": 2, "def_path": SCOUT, "cell": [1, 0], "health": 1},
			{"unit_id": 3, "def_path": SCOUT, "cell": [3, 0], "health": 2}]},
		{"name": "blue", "units": [
			{"unit_id": 1, "def_path": "res://src/unit/definitions/marine.tres", "cell": [0, 0], "health": 2}]},
	], "tile_resources": {HexGrid.get_cell_key(-2, 0): 5, HexGrid.get_cell_key(3, 0): 3}}
	return MatchSession.new(state, "game", "first").submit({"red": [
		{"unit_id": 2, "action_key": "move_short", "path": [[1, 0], [2, 0], [3, 0]], "end_point": destination}
	], "blue": [
		{"unit_id": 1, "action_key": "move_short", "path": [[0, 0]], "end_point": [1, 0]},
		{"unit_id": 1, "action_key": "attack_ray", "path": [], "end_point": [4, 0]}
	]})


static func _moving_sight(tests: Node) -> bool:
	var result := _chase([4, 0])
	var blue := View.prepare(result, "blue")
	var move: Dictionary = blue.phases[2]
	if result.final_state.groups[0].units.size() != 1 or JSON.stringify(blue) != JSON.stringify(View.prepare(_chase([3, 1]), "blue")):
		tests._fail("An unseen death and an unseen survivor must be indistinguishable")
		return false
	if move.actions[0].path != [[1, 0], [2, 0], [3, 0]] or move.actions[0].destination != [3, 0] \
			or move.transitions.size() != 2 or not move.unit_changes[2].disappeared \
			or move.unit_changes[3].before != {} or move.unit_changes[3].after.cell != [3, 0] \
			or TurnResult.rebuild_state(blue.starting_state, blue.phases, 8) != blue.final_state:
		tests._fail("Follow moving sight across clipped paths and changes to visible units and tiles")
		return false
	tests._pass("Moving sight")
	return true


static func _round_trip(tests: Node) -> bool:
	var result := _chase([4, 0])
	var red := View.prepare(result, "red")
	var wire: Dictionary = JSON.parse_string(JSON.stringify(View.to_dict(red)))
	var restored := View.from_dict(wire)
	if restored != red or restored.is_empty() or not restored.phases[3].unit_changes[2].removed \
			or restored.phases[3].unit_changes[2].disappeared \
			or TurnResult.rebuild_state(restored.starting_state, restored.phases, 8) != restored.final_state:
		tests._fail("The other side sees its casualty and advances to the next turn after JSON replay")
		return false
	var missing_change := wire.duplicate(true)
	missing_change.phases[3].unit_changes.erase("@2")
	var missing_visibility := wire.duplicate(true)
	missing_visibility.phases[3].unit_changes["@2"].erase("disappeared")
	var bad_path := wire.duplicate(true)
	bad_path.phases[2].actions[0].path[0] = []
	var bad_state := wire.duplicate(true)
	bad_state.starting_state.groups[0].units[0].cell = []
	for invalid in [missing_change, missing_visibility, bad_path, bad_state]:
		if not View.from_dict(invalid).is_empty():
			tests._fail("Malformed coordinates and incomplete victim changes must fail before playback")
			return false
	wire.phases[3].hits[0].erase("target_id")
	if not View.from_dict(wire).is_empty():
		tests._fail("Reject incomplete player views")
		return false
	tests._pass("Player view round trip")
	return true


static func _summary(tests: Node) -> bool:
	var state := {"groups": [
		{"name": "red", "units": [{"unit_id": 2, "def_path": "res://src/unit/definitions/zergling.tres",
			"cell": [0, 0], "health": 1}]},
		{"name": "blue", "units": [
			{"unit_id": 1, "def_path": SCOUT, "cell": [0, 0], "health": 1},
			{"unit_id": 3, "def_path": SCOUT, "cell": [1, 0], "health": 1, "effects": [
				{"kind": "HealOverTime", "duration": 1, "params": {"heal_per_turn": 1}}]}]},
	]}
	var result := MatchSession.new(state, "game", "first").submit({"blue": [
		{"unit_id": 1, "action_key": "move_short", "path": [[0, 0]], "end_point": [1, 0]},
		{"unit_id": 3, "action_key": "attack_ray", "path": [], "end_point": [1, 1]}
	]})
	var blue := View.prepare(result, "blue")
	var red := View.prepare(result, "red")
	if not red.phases[2].cancellations.is_empty() or blue.phases[2].cancellations.size() != 1 \
			or blue.phases[2].cancellations[0].cause_phase != "fast ability" \
			or blue.phases[3].actions[0].reason != "miss" or blue.phases[7].effects.size() != 2 \
			or blue.phases[7].hits[0].effect_id != 0:
		tests._fail("Show witnessed misses and effects, keeping cancelled orders private")
		return false
	tests._pass("Player summary")
	return true


static func _excursion(hidden: Array) -> Dictionary:
	var state := {"groups": [
		{"name": "red", "units": [
			{"unit_id": 2, "def_path": SCOUT, "cell": [1, 0], "health": 2},
			{"unit_id": 3, "def_path": SCOUT, "cell": [0, 1], "health": 2}]},
		{"name": "blue", "units": [
			{"unit_id": 1, "def_path": MOUNTAIN, "cell": [0, 0], "health": 2}]},
	]}
	var result := MatchSession.new(state, "game", "first").submit({"red": [
		{"unit_id": 2, "action_key": "fast_move", "path": [[1, 0]], "end_point": hidden},
		{"unit_id": 2, "action_key": "move_short", "path": [hidden], "end_point": [1, 0]}
	]})
	return View.prepare(result, "blue")


static func _reentry(tests: Node) -> bool:
	var view := _excursion([2, 0])
	if JSON.stringify(view) != JSON.stringify(_excursion([1, 1])) \
			or not view.phases[2].unit_changes[2].appeared or view.phases[2].actions != [] \
			or TurnResult.rebuild_state(view.starting_state, view.phases, 8) != view.final_state:
		tests._fail("Re-entry must reconstruct the visible roster without exposing a hidden path")
		return false
	tests._pass("Re-entry")
	return true

static func _spawn_identity(tests: Node) -> bool:
	var opening := {"turn": 1, "groups": [
		{"name": "blue", "resources": {"people": 3}, "units": [
			{"unit_id": 4, "def_path": SCOUT, "cell": [0, 0], "health": 3}]},
		{"name": "red", "resources": {"people": 3}, "units": [
			{"unit_id": 5, "def_path": SCOUT, "cell": [9, 0], "health": 1}]},
	]}
	var views := []
	for key in ["explode", "reload", "spawn_scout", "rest_no_energy"]:
		var hidden_id := 893 if key == "rest_no_energy" else 5
		opening.groups[1].units[0].unit_id = hidden_id
		var session := MatchSession.new(opening, "game", "one", 0, false)
		var first := session.submit({"red": [{"unit_id": hidden_id, "action_key": key, "end_point": [9, 0]}]})
		var restored := TurnResult.from_dict(JSON.parse_string(JSON.stringify(first.to_dict())))
		var resumed := MatchSession.new(restored.reconstruct(8), "game", "one", 0, false)
		var second := resumed.submit({"blue": [{"unit_id": 4, "action_key": "spawn_scout", "end_point": [0, 0]}]})
		var child: int = second.phases[6].actions[0].spawned_unit_id
		views.append(View.to_dict(View.prepare(second, "blue")))
		var replay := PureStateReplayV1.build(opening, session.history() + resumed.history())
		if child == 5 or views.back() != views.front() or replay.result.final_state_hash != PureStateHash.hash_state(resumed.state()) \
				or not PureStateReplayV1.verify(replay).verified:
			tests._fail("A restored spawn must never reuse an ID or disclose a hidden death or spawn")
			return false
	tests._pass("Private stable spawn IDs survive restoration and independent replay")
	return true
