extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Lead = preload("res://src/simulation/lead_shot.gd")


static func run_all(tests: Node) -> bool:
	for kind in ["scout", "marine", "excavator"]:
		if not _check(tests, kind):
			return false
	return true


static func _check(tests: Node, kind: String) -> bool:
	var hydra := Fixtures._make_unit(1, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var start := Vector2i(2, 0)
	if kind == "marine":
		start = Vector2i(2, 1)
	elif kind == "excavator":
		start = Vector2i(0, 2)
	var mover := Fixtures._make_unit(2, "res://src/unit/definitions/%s.tres" % kind, start)
	var state := {
		"hex_radius": 3, "observer_group": "zerg", "tile_resources": {},
		"groups": [{"name": "zerg", "units": [hydra]}, {"name": "terran", "units": [mover]}],
	}
	var legal := PureStateLegalActions.get_legal_actions(state, 1)
	var candidates := []
	for shot in legal:
		if shot.action_key == "attack_hydralisk" and shot.end_point in [[2, 0], [-2, 0]]:
			candidates.append({"actions": [shot], "proposal_score": 0.0, "intent": "commit"})
	var replies := []
	for move in PureStateLegalActions.get_legal_actions(state, 2):
		if move.action_key == "move_short" and move.end_point == [1, 1]:
			replies.append({"actions": [move]})
	if candidates.size() != 2 or replies.size() != 1:
		tests._fail("expected two shots and a legal move for " + kind)
		return false
	var snapshot := [state, candidates, replies].duplicate(true)
	var revised := Lead.revise(state, "zerg", candidates, replies)
	if revised != Lead.revise(state, "zerg", candidates, replies) or snapshot != [state, candidates, replies] \
			or revised.size() != 2 or revised[0] != candidates[0] or revised[1].actions[0] not in legal:
		tests._fail("lead shot must preserve inputs, width, legality and incumbent")
		return false
	var turn := PureStateSimulator.simulate_turn(state, {"zerg": revised[1].actions, "terran": replies[0].actions})
	var after := TurnExecutionCore.find_unit_by_id(turn.next_state, 2)
	if not after.is_empty() and after.unit.health >= mover.health:
		tests._fail("expected the simulator to confirm a hit on the moving " + kind)
		return false
	var base := {"total": 0.0, "terminal": 0.0}
	var adjusted := Lead.adjust(state, "zerg", revised[1].actions, replies, base)
	if adjusted.total <= 0 or base.total != 0 or Lead.adjust(state, "zerg", revised[0].actions, replies, base) != base:
		tests._fail("only the predicted hit should receive credit")
		return false
	for terminal in [{"total": 0.0, "draw": true}, {"total": -100000.0, "terminal": -100000.0}]:
		if Lead.adjust(state, "zerg", revised[1].actions, replies, terminal) != terminal:
			tests._fail("terminal scores must remain unchanged")
			return false
	if Lead.revise(state, "zerg", candidates, []) != candidates:
		tests._fail("no modeled movement should leave proposals unchanged")
		return false
	return true
