extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Forecast = preload("res://src/simulation/forecast_fire.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")


static func run_all(tests: Node) -> bool:
	return _check(tests, "terran", "hydralisk", 0) and _check(tests, "zerg", "marine", 1)


static func _check(tests: Node, side: String, shooter: String, q: int) -> bool:
	var enemy := "zerg" if side == "terran" else "terran"
	var gun := Fixtures._make_unit(1, "res://src/unit/definitions/%s.tres" % shooter, Vector2i(q, 0))
	var runner := "marine" if side == "terran" else "zergling"
	var mover := Fixtures._make_unit(2, "res://src/unit/definitions/%s.tres" % runner, Vector2i(1, 0))
	var state := {
		"hex_radius": 2, "command_hexes": {enemy: [2, 0], side: [-2, 0]},
		"groups": [{"name": enemy, "units": [gun]}, {"name": side, "units": [mover]}],
		"tile_resources": {},
	}
	var legal := PureStateLegalActions.get_legal_actions(state, 1)
	var replies := []
	for action in legal:
		var hits := Footprint.estimate(state, [action])
		if hits.is_empty() or hits.has(Vector2i(2, 0)):
			continue
		replies.append({"actions": [action], "proposal_score": 0.0, "intent": "commit"})
		if replies.size() == 4:
			break
	var own := []
	for action in PureStateLegalActions.get_legal_actions(state, 2):
		if action.action_key in ["fast_move", "move_short"] and action.end_point in [[1, 1], [2, 0]]:
			own.append({"actions": [action]})
	if own.size() != 2 or replies.size() != 4:
		tests._fail("expected two moves and four attacks outside the command hex")
		return false
	var snapshot := [state, own, replies].duplicate(true)
	var revised := Forecast.select(state, side, own, replies, replies)
	if snapshot != [state, own, replies] or revised != Forecast.select(state, side, own, replies, replies):
		tests._fail("forecast changed inputs or failed to reproduce its choice")
		return false
	if revised.size() != 4 or revised.slice(0, 3) != replies.slice(0, 3) or revised[3].actions[0] not in legal \
			or not Footprint.estimate(state, revised[3].actions).has(Vector2i(2, 0)):
		tests._fail("expected a legal predictive command shot beyond the reply pool for " + enemy)
		return false
	if Forecast.select(state, side, [], replies, replies) != replies:
		tests._fail("no projected movement should preserve the matrix")
		return false
	if shooter == "hydralisk":
		if not _check_duplicate_move(tests, state.duplicate(true), own, replies):
			return false
		# Each alternative shot is the sole defense against a visible unit.
		for i in range(1, 4):
			var cell: Array = replies[i].actions[0].end_point
			state.groups[1].units.append(Fixtures._make_unit(i + 2, mover.def_path, Vector2i(cell[0], cell[1])))
		if Forecast.select(state, side, own, replies, replies) != replies:
			tests._fail("forecast displaced a unique defensive shot")
			return false
	return true


static func _check_duplicate_move(tests: Node, state: Dictionary, own: Array, replies: Array) -> bool:
	var companion := Fixtures._make_unit(3, "res://src/unit/definitions/zergling.tres", Vector2i(-1, 0))
	state.groups[0].units.append(companion)
	var moves := PureStateLegalActions.get_legal_actions(state, 3)
	var back := moves.filter(func(a): return a.end_point == [-2, 0])[0] as Dictionary
	var forward := moves.filter(func(a): return a.end_point == [0, 0])[0] as Dictionary
	var advance := PureStateLegalActions.get_legal_actions(state, 1).filter(
		func(a): return a.action_key == "move_short" and a.end_point == [1, 0]
	)[0] as Dictionary
	var plans := []
	for orders in [[advance, forward], [replies[0].actions[0], back], [replies[1].actions[0], back], [advance, back]]:
		plans.append({
			"actions": orders, "proposal_score": 0.0,
			"intent": PureStatePlanIntents.classify_plan(state, "zerg", orders),
		})
	# Moving toward the Marine takes the shooter farther from its objective.
	# Only the companion earns an objective bonus, which survives the edit.
	var shooter: Dictionary = state.groups[0].units[0]
	var retained := PureStatePlans._score_action(state, "zerg", companion, back) + PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT
	plans[3].proposal_score = retained + PureStatePlans._score_action(state, "zerg", shooter, advance)
	var revised := Forecast.select(state, "terran", own, plans, plans)
	if plans[0].intent == plans[3].intent or revised.slice(0, 3) != plans.slice(0, 3) \
			or revised[3].actions[1] != back or not Footprint.estimate(state, revised[3].actions).has(Vector2i(2, 0)):
		tests._fail("expected predictive fire for a move repeated under different companion intents")
		return false
	var expected := retained + PureStatePlans._score_action(state, "zerg", shooter, revised[3].actions[0])
	if not is_equal_approx(revised[3].proposal_score, expected) or revised[3].objective_progress != 1:
		tests._fail("replacing a retreat must preserve signed progress without refunding an unearned bonus")
		return false
	return true
