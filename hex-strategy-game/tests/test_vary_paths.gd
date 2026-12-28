extends RefCounted

const Paths = preload("res://src/simulation/vary_paths.gd")


static func run_all(tests: Node) -> bool:
	var marine := _unit(1, "marine", [2, 0])
	var zergling := _unit(2, "zergling", [0, 0])
	var state := {"observer_group": "zerg", "groups": [
		{"name": "terran", "units": [marine]},
		{"name": "zerg", "units": [zergling]},
	]}
	var advance := {"unit_id": 2, "action_key": "fast_move", "path": [[1, 0]], "end_point": [1, 0]}
	var best := {"actions": [advance], "proposal_score": 2.0}
	var choices := {2: [{"action": advance, "score": 2.0}]}
	var before := [state, best, choices].duplicate(true)
	var dodge := Paths.propose(state, "zerg", best, choices, [], [best])
	var legal := PureStateLegalActions.get_legal_actions(state, 2)
	var fire := Paths.DamageFootprint.estimate(state, PureStateLegalActions.get_legal_actions(state, 1))
	if dodge.is_empty() or dodge.actions[0] not in legal or Paths._target(dodge.actions[0]) in fire:
		tests._fail("Zerg must recover a legal escape from visible fire omitted by the reply beam")
		return false
	if before != [state, best, choices] or Paths.propose(state, "zerg", best, choices, [], [best]) != dodge:
		tests._fail("Path alternatives must be repeatable without modifying inputs")
		return false
	if not Paths.propose(state, "terran", best, choices, [], [best]).is_empty():
		tests._fail("Only propose from the acting side's observation")
		return false

	state.groups[0].units = [_unit(1, "medic", [2, 0])]
	if not Paths.propose(state, "zerg", best, choices, [], [best]).is_empty():
		tests._fail("A clear move with no objective should be left alone")
		return false
	var arrival := {"unit_id": 1, "action_key": "move_short", "path": [[1, 0]], "end_point": [1, 0]}
	var replies := [{"actions": [arrival]}]
	state.groups[1].units.append(_unit(3, "zergling", dodge.actions[0].end_point))
	var avoid := Paths.propose(state, "zerg", best, choices, replies, [best])
	if avoid.is_empty() or avoid.actions[0].end_point in [advance.end_point, dodge.actions[0].end_point]:
		tests._fail("Avoid both the predicted arrival and a friendly unit without an order")
		return false

	state.groups[1].units[1].cell = [1, 0]
	var split := Paths.propose(state, "zerg", best, choices, [], [best])
	if split.is_empty() or split.actions[0].end_point == advance.end_point:
		tests._fail("Separate stacked allies even without a predicted threat")
		return false

	state.groups[0].units = [marine]
	state.observer_group = "terran"
	state.groups[1].units.resize(1)
	state.command_hexes = {"terran": [-3, 0], "zerg": [3, 0]}
	marine.cell = [0, 0]
	zergling.cell = [0, 1]
	best.actions = [arrival]
	var shot := Paths.propose(state, "terran", best, {}, [], [best])
	if shot.is_empty() or shot.actions[0].action_key != "attack_short" or shot.actions[0].end_point != zergling.cell:
		tests._fail("Test a shot instead of rushing the command hex")
		return false
	var ranked := [best, shot]
	for i in 2:
		var step := Paths.propose(state, "terran", best, {}, [], ranked)
		if step.is_empty() or step in ranked or step.actions[0].action_key != "move_short":
			tests._fail("Offer distinct lateral alternatives before waiting")
			return false
		ranked.append(step)
	var delay := Paths.propose(state, "terran", best, {}, [], ranked)
	if delay.is_empty() or delay.actions[0].action_key not in PureStatePlans.REST_ACTION_KEYS:
		tests._fail("Try delaying the advance after the shot and sidesteps have been evaluated")
		return false
	ranked.append(delay)
	if not Paths.propose(state, "terran", best, {}, [], ranked).is_empty():
		tests._fail("Never repeat an evaluated proposal")
		return false
	tests._pass("Both sides can vary movement using visible risks and legal alternatives")
	return true


static func _unit(id: int, definition: String, cell: Array) -> Dictionary:
	return {"unit_id": id, "def_path": "res://src/unit/definitions/%s.tres" % definition,
		"cell": cell, "health": 2, "max_health": 2, "energy": 0, "max_energy": 0}
