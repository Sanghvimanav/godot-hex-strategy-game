extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	var ok := true
	for combined in [false, true]:
		ok = _check_defense(tests, true, combined) and ok
		ok = _check_defense(tests, false, combined) and ok
	return ok


## A second Zergling draws fire away from the command. Test a two-hit holder
## and a wounded runner sharing the Scout's hex before the simultaneous move.
static func _check_defense(tests: Node, holding: bool, combined: bool) -> bool:
	var marine := Fixtures._make_unit(1, "res://src/unit/definitions/marine.tres", Vector2i(2, 0))
	var scout := Fixtures._make_unit(2, "res://src/unit/definitions/scout.tres", Vector2i(2, 1))
	var origin := Vector2i(3, 0) if holding else Vector2i(2, 1)
	var threat := Fixtures._make_unit(3, "res://src/unit/definitions/zergling.tres", origin)
	threat.health = 2 if holding else 1
	var other := Fixtures._make_unit(4, threat.def_path, Vector2i(1, 1))
	var state := {
		"hex_radius": 3, "command_hexes": {"terran": [3, 0], "zerg": [-3, 0]},
		"groups": [
			{"name": "terran", "units": [marine, scout]},
			{"name": "zerg", "units": [threat, other]},
		], "tile_resources": {},
	}
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	settings.retain_joint = true
	var base := GameplayAI.new().plan_turn(state, "guard", 1, "terran", "zerg", settings)
	settings.terran_guard = true
	settings.terran_position = combined
	var trial := GameplayAI.new().plan_turn(state, "guard", 1, "terran", "zerg", settings)
	if not base.valid or not trial.valid or trial.diagnostics.get("terran_trial", {}).get("guard") != "added" \
			or trial.diagnostics.simulations_run > 16 or base.actions == trial.actions:
		tests._fail("expected a selected Terran defense within the retained budget")
		return false
	for order in trial.actions:
		if order not in PureStateLegalActions.get_legal_actions(state, order.unit_id):
			tests._fail("illegal guard order")
			return false

	var companion := PureStateLegalActions.get_legal_actions(state, other.unit_id).filter(
		func(order): return order.action_key == "reload"
	)
	if companion.size() != 1:
		tests._fail("missing companion reload")
		return false
	var threats := 0
	var escapes := 0
	for action in PureStateLegalActions.get_legal_actions(state, threat.unit_id):
		var reply := [action, companion[0]]
		var before := PureStateGameRollout.resolve_joint_turn(state, "terran", base.actions, "zerg", reply)
		var after := PureStateGameRollout.resolve_joint_turn(state, "terran", trial.actions, "zerg", reply)
		if action.end_point == state.command_hexes.terran:
			threats += 1
			if before.capture.occupants.zerg != [threat.unit_id] or before.capture.completed.zerg != holding:
				tests._fail("expected a baseline entry or capture")
				return false
		else:
			escapes += 1
		if after.capture.completed.zerg or not after.capture.occupants.zerg.is_empty():
			tests._fail("guard allowed Zerg command occupancy")
			return false
	if threats != 1 or escapes != (3 if holding else 4):
		tests._fail("missing command threat or alternative replies")
		return false
	if holding and not combined:
		# The same holder is now out of sight. A hidden capture cannot create a proposal.
		marine.cell = [-3, 0]
		scout.cell = [-2, 0]
		var hidden := GameplayAI.new().plan_turn(state, "guard", 1, "terran", "zerg", settings)
		if not hidden.valid or hidden.diagnostics.terran_trial.guard != "none":
			tests._fail("unseen holder triggered guard")
			return false
	tests._pass("Terran guard denied command occupancy across %d replies" % (escapes + threats))
	return true
