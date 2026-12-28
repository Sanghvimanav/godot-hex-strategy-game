extends RefCounted

const Hold = preload("res://src/simulation/supported_hold.gd")
const Fixtures = preload("res://tests/test_secure_entry.gd")


static func run_all(tests: Node) -> bool:
	var ling := Fixtures._unit(1, "zergling", [0, 2])
	var hydra := Fixtures._unit(2, "hydralisk", [0, -2])
	var marine := Fixtures._unit(3, "marine", [-1, 2])
	var state := {
		"observer_group": "zerg", "hex_radius": 3, "tile_resources": {},
		"command_hexes": {"terran": [0, 3], "zerg": [0, -3]},
		"groups": [{"name": "zerg", "units": [ling, hydra]}, {"name": "terran", "units": [marine]}],
	}
	var moves := PureStateLegalActions.get_legal_actions(state, 1)
	var entry: Dictionary = moves.filter(func(a): return a.end_point == [0, 3]).front()
	var row := {"actions": [entry], "proposal_score": 1.0}
	var pool := [row, row, row, row]
	var revised := Hold.revise(state, "zerg", pool, [])
	if revised.size() != 4 or revised.slice(0, 3) != pool.slice(0, 3) or revised.back() == row \
			or revised.back().actions.front() not in moves or pool.back() != row:
		tests._fail("Offer one legal delay without displacing lead or pursuit")
		return false
	var after := state.duplicate(true)
	after.groups[0].units[0].cell = [0, 3]
	var defender: Dictionary = after.groups[1].units[0]
	defender.cell = [0, 2]
	var base := PureStateEvaluator.evaluate_breakdown(after, "zerg")
	var secure := Hold.SecureEntry.adjust(after, "zerg", base)
	var snapshot := [state, after, secure].duplicate(true)
	var result := Hold.adjust(state, "zerg", after, secure)
	if result.total >= secure.total or result.objective != secure.objective or [state, after, secure] != snapshot:
		tests._fail("Price isolated loss once and preserve secure entry's objective")
		return false
	after.groups[0].units[1].cell = [0, 1]
	if Hold.adjust(state, "zerg", after, secure) != secure:
		tests._fail("A nearby ally can support the hold")
		return false
	after.groups[0].units[1].cell = [0, -2]
	defender.cell = [-1, 2]
	base = PureStateEvaluator.evaluate_breakdown(after, "zerg")
	var missed := Hold.adjust(state, "zerg", after, base)
	if missed.raw_objective != base.raw_objective - Hold.Rules.OBJECTIVE_OCCUPANCY_WEIGHT or missed.total >= base.total:
		tests._fail("Account for a legal approach omitted from the modeled replies")
		return false
	marine.effects = [{"kind": "Stun", "duration": 1}]
	if Hold.adjust(state, "zerg", after, base) != base:
		tests._fail("A stunned defender cannot approach during entry")
		return false
	defender.cell = [0, 2]
	after.turn_outcome = {"winner": "zerg", "termination_reason": "command_hex_capture"}
	var win := PureStateEvaluator.evaluate_breakdown(after, "zerg")
	if Hold.adjust(state, "zerg", after, win) != win:
		tests._fail("Preserve completed captures")
		return false
	if not _sidestep():
		tests._fail("Offer a threatened sidestep alongside fast pursuit when only a lower row enters")
		return false
	tests._pass("Supported command entries and legal alternatives")
	return true


static func _sidestep() -> bool:
	var hydra := Fixtures._unit(3, "hydralisk", [0, -2])
	hydra.health = 2
	var state := {
		"observer_group": "zerg", "hex_radius": 3, "tile_resources": {},
		"command_hexes": {"terran": [0, 3], "zerg": [0, -3]},
		"groups": [
			{"name": "zerg", "units": [Fixtures._unit(1, "shardling", [-1, 3]),
				Fixtures._unit(2, "zergling", [1, -1]), hydra]},
			{"name": "terran", "units": [Fixtures._unit(4, "marine", [-1, 2]),
				Fixtures._unit(5, "scout", [-1, 1]), Fixtures._unit(6, "excavator", [1, 0])]},
		],
	}
	var strike := _order(state, 2, "fast_move", [1, 0])
	var entry := _order(state, 1, "move_short", [0, 3])
	var rest := _order(state, 1, "rest_no_energy", [-1, 3])
	var step := _order(state, 1, "move_short", [-2, 3])
	var advance := _order(state, 3, "move_short", [0, -1])
	var lead := {"actions": [rest, strike, advance], "proposal_score": 0.0}
	var pursuit := {"actions": [entry, strike, advance], "proposal_score": 0.0}
	var pool := [lead, lead, pursuit, lead]
	var replies := [{"actions": [_order(state, 5, "attack_ray", [-1, 3])]}]
	if {} in [strike, entry, rest, step, advance, replies.front().actions.front()]:
		return false
	var legal := PureStateLegalActions.get_legal_actions(state, 4)
	if not Hold.Footprint.estimate(state, legal).has(Vector2i(-2, 3)):
		return false
	var revised := Hold.revise(state, "zerg", pool, replies)
	if revised.slice(0, 3) != pool.slice(0, 3) or revised.back().actions != [step, strike, advance]:
		return false
	var entered := state.duplicate(true)
	entered.groups[0].units[0].cell = entry.end_point
	var base := PureStateEvaluator.evaluate_breakdown(entered, "zerg")
	var exposed := Hold.adjust(state, "zerg", entered, Hold.SecureEntry.adjust(entered, "zerg", base))
	var delayed := state.duplicate(true)
	delayed.groups[0].units[0].cell = step.end_point
	return exposed.total < PureStateEvaluator.evaluate(delayed, "zerg")


static func _order(state: Dictionary, id: int, key: String, target: Array) -> Dictionary:
	for order in PureStateLegalActions.get_legal_actions(state, id):
		if order.action_key == key and order.end_point == target:
			return order
	return {}
