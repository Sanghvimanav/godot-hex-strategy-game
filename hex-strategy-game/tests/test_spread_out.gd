extends RefCounted

const Spread = preload("res://src/simulation/spread_out.gd")
const Fixture = preload("res://tests/test_vary_paths.gd")


static func run_all(tests: Node) -> bool:
	var state := {"observer_group": "zerg", "groups": [
		{"name": "terran", "units": [Fixture._unit(1, "scout", [2, 0])]},
		{"name": "zerg", "units": [
			Fixture._unit(2, "shardling", [-1, 0]),
			Fixture._unit(3, "zergling", [0, -1]),
		]},
	]}
	var stack := [_order(state, 2, "move_short"), _order(state, 3, "fast_move")]
	var replies := [{"actions": [_order(state, 1, "attack_ray")]}]
	var rows := [{"actions": [], "proposal_score": 3.0}, {"actions": stack, "proposal_score": 2.0}]
	var score := {"terminal": 0.0, "total": 10.0}
	var before := [state, replies, rows, score].duplicate(true)
	var revised := Spread.revise(state, "zerg", rows, replies)
	var split: Array = revised[1].actions
	if revised.size() != rows.size() or revised[0] != rows[0] or split == stack:
		tests._fail("Offer a split without growing the beam or removing its leader")
		return false
	for action in split:
		if action not in PureStateLegalActions.get_legal_actions(state, action.unit_id):
			tests._fail("Every split order must be legal")
			return false
	var predicted := Spread.adjust(state, "zerg", stack, replies, score)
	var possible := Spread.adjust(state, "zerg", stack, [], score)
	if predicted.total >= possible.total or possible.total >= score.total or Spread.adjust(state, "zerg", split, replies, score) != score:
		tests._fail("A shared Scout shot should favor splitting even if omitted by reply selection")
		return false
	if before != [state, replies, rows, score] or Spread.revise(state, "zerg", rows, replies) != revised:
		tests._fail("Formation checks must be deterministic and leave inputs unchanged")
		return false
	for outcome in [{"terminal": 1.0}, {"draw": true}, {"termination_reason": "turn_cap"}]:
		var terminal := score.merged(outcome, true)
		if Spread.adjust(state, "zerg", stack, replies, terminal) != terminal:
			tests._fail("Formation risk must preserve terminal scores")
			return false
	state.groups[0].units.clear()
	if Spread.adjust(state, "zerg", stack, [], score) != score or Spread.revise(state, "zerg", rows, []) != rows:
		tests._fail("A stack with no visible threat should be unchanged")
		return false
	tests._pass("Spread out under visible fire within the existing candidate budget")
	return true


static func _order(state: Dictionary, id: int, key: String) -> Dictionary:
	for action in PureStateLegalActions.get_legal_actions(state, id):
		if action.action_key == key and action.end_point == [0, 0]:
			return action
	return {}
