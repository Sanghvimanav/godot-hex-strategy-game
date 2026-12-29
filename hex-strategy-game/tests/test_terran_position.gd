extends RefCounted

const Position = preload("res://src/simulation/terran_position.gd")


static func run_all(tests: Node) -> bool:
	var state := {"groups": [
		{"name": "terran", "units": [
			{"unit_id": 1, "cell": [0, 0], "health": 4},
			{"unit_id": 2, "cell": [0, 1], "health": 4},
		]},
		{"name": "zerg", "units": [{"unit_id": 3, "cell": [2, -1], "health": 4}]},
	]}
	var advance := _move([1, 0])
	var sidestep := _move([-1, 0])
	var shot := {"unit_id": 2, "action_key": "attack_short", "path": [], "end_point": [1, 0]}
	var best := {"actions": [advance, shot], "proposal_score": 6.0}
	var choices := {1: [
		{"action": advance, "score": 2.0},
		{"action": _move([0, 1]), "score": 1.5},
		{"action": _move([1, -1]), "score": 1.0},
		{"action": sidestep, "score": -1.0},
	]}
	var replies := [
		{"actions": [{"unit_id": 3, "action_key": "attack_short", "path": [], "end_point": [1, 0]}]},
		{"actions": [{"unit_id": 3, "action_key": "move_short", "path": [[1, -1]], "end_point": [1, -1]}]},
	]
	if not Position.propose(state, best, choices, replies, [best]).is_empty():
		tests._fail("Positioning must require a Terran observation")
		return false
	state.observer_group = "terran"
	var inputs := [state, best, choices, replies]
	var before := inputs.duplicate(true)
	var plan := Position.propose(state, best, choices, replies, [best])
	if plan.get("actions") != [sidestep, shot] or plan.proposal_score != 3.0:
		tests._fail("Sidestep should avoid fire, friendly occupancy and enemy arrivals while preserving our shot")
		return false
	if inputs != before or Position.propose(state, best, choices, replies, [best]) != plan:
		tests._fail("Position proposal must be deterministic and preserve its inputs")
		return false
	if not Position.propose(state, best, choices, replies, [best, plan]).is_empty():
		tests._fail("A previously evaluated sidestep cannot consume another row")
		return false
	if not Position.propose(state, best, choices, [], [best]).is_empty():
		tests._fail("Without risk or progress, keep the incumbent")
		return false
	state.command_hexes = {"terran": [-4, 0], "zerg": [4, 0]}
	if Position.propose(state, plan, choices, [], [plan]).get("actions") != best.actions:
		tests._fail("With a clear route, try the greatest command advance")
		return false
	tests._pass("Terran movement avoids contested cells and preserves companion orders")
	return true


static func _move(cell: Array) -> Dictionary:
	return {"unit_id": 1, "action_key": "move_short", "path": [cell], "end_point": cell}
