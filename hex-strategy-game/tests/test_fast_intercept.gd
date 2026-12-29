extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Intercept = preload("res://src/simulation/fast_intercept.gd")


static func run_all(tests: Node) -> bool:
	var ling := Fixtures._make_unit(1, "res://src/unit/definitions/zergling.tres", Vector2i.ZERO)
	var worker := Fixtures._make_unit(2, "res://src/unit/definitions/excavator.tres", Vector2i(1, 0))
	ling.health = 1
	worker.health = 1
	var world := {
		"hex_radius": 3, "tile_resources": {},
		"groups": [{"name": "zerg", "units": [ling]}, {"name": "terran", "units": [worker]}],
	}
	var view := GameplayAI.new().observe(world, "intercept", 1, "zerg")
	var moves := PureStateLegalActions.get_legal_actions(view, 1)
	var pool := []
	for move in moves:
		if move.action_key == "fast_move" and move.end_point in [[-1, 0], [0, -1], [0, 1]]:
			pool.append({"actions": [move], "proposal_score": 0.0})
	var replies := PureStateLegalActions.get_legal_actions(view, 2).filter(func(a): return a.action_key == "move_short" and a.end_point == [2, 0])
	if pool.size() != 3 or replies.size() != 1:
		tests._fail("invalid interception fixture")
		return false
	var pair := pool.slice(0, 2)
	if Intercept.revise(view, "zerg", pair, []) != pair:
		tests._fail("a two-row pool has no free slot between incumbent and defense")
		return false
	var original := pool.duplicate(true)
	var choices := Intercept.revise(view, "zerg", pool, [{"actions": replies}])
	if pool != original or choices.size() != 3 or choices.front() != pool.front() or choices.back() != pool.back() or choices[1].actions[0] not in moves:
		tests._fail("interception must preserve incumbent, final row, legality and budget")
		return false
	var turn := PureStateSimulator.simulate_turn(view, {"zerg": choices[1].actions, "terran": replies})
	if not TurnExecutionCore.find_unit_by_id(turn.next_state, 2).is_empty():
		tests._fail("fast contact must kill the wounded worker before its normal move")
		return false
	worker.cell = [3, 0]
	var hidden := GameplayAI.new().observe(world, "hidden", 1, "zerg")
	if not hidden.groups[1].units.is_empty() or Intercept.revise(hidden, "zerg", pool, []) != pool:
		tests._fail("an unseen worker must not attract a pursuit")
		return false
	tests._pass("fast passive intercepts a visible worker before escape")
	return true
