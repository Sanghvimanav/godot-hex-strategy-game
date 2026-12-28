extends RefCounted

const SecureEntry = preload("res://src/simulation/secure_entry.gd")
const BONUS := PureStateCommandHexRules.OBJECTIVE_OCCUPANCY_WEIGHT


static func run_all(tests: Node) -> bool:
	var holder := _unit(1, "zergling", [3, 0])
	var marine := _unit(2, "marine", [2, 0])
	var state := {
		"observer_group": "zerg", "hex_radius": 3,
		"command_hexes": {"terran": [3, 0], "zerg": [-3, 0]},
		"groups": [
			{"name": "zerg", "units": [holder]},
			{"name": "terran", "units": [marine]},
		],
	}
	if not _check(state, -BONUS):
		tests._fail("A lethal shot should remove only the occupancy bonus")
		return false
	state.observer_group = "terran"
	if not _check(state, BONUS):
		tests._fail("The defender should see the opposite adjustment")
		return false
	var survivor := _unit(4, "zergling", [3, 0])
	survivor.health = 2
	state.groups[0].units.append(survivor)
	if not _check(state, 0):
		tests._fail("A surviving holder preserves the shared command bonus")
		return false
	state.groups[0].units.pop_back()
	holder.health = 2
	if not _check(state, 0):
		tests._fail("Alternative orders by one marine cannot combine")
		return false
	state.groups[1].units.append(_unit(3, "marine", [2, 1]))
	if not _check(state, BONUS):
		tests._fail("Legal fire from two defenders should combine")
		return false
	marine.effects = [{"kind": "Stun", "duration": 1}]
	if not _check(state, 0):
		tests._fail("Stunned defenders cannot contribute")
		return false
	marine.effects = []
	for winner in ["zerg", ""]:
		state.turn_outcome = {"winner": winner, "draw": winner == "", "termination_reason": "command_hex_capture"}
		if not _check(state, 0):
			tests._fail("Terminal wins and draws must keep their score")
			return false
	state.erase("turn_outcome")
	state.groups[1].units.pop_back()
	marine.cell = [-3, 0]
	holder.cell = [-2, 0]
	if not _check(state, -BONUS):
		tests._fail("Legal fast movement enables a zergling passive strike")
		return false
	holder.cell = [0, 0]
	if not _check(state, 0):
		tests._fail("An out-of-range defender should preserve occupancy credit")
		return false
	tests._pass("Secure entry adjusts only vulnerable, unresolved command holds")
	return true


static func _unit(id: int, kind: String, cell: Array) -> Dictionary:
	return {"unit_id": id, "cell": cell, "health": 1, "energy": 0,
		"def_path": "res://src/unit/definitions/%s.tres" % kind}


static func _check(state: Dictionary, delta: float) -> bool:
	var side: String = state.observer_group
	var base := PureStateEvaluator.evaluate_breakdown(state, side)
	var before := [state, base].duplicate(true)
	var result := SecureEntry.adjust(state, side, base)
	if before != [state, base]:
		return false
	if delta == 0:
		return result == base
	var expected := PureStateEvaluator._bounded_objective(base.raw_objective + delta)
	return result.raw_objective == base.raw_objective + delta and result.objective == expected \
		and is_equal_approx(result.total, base.total - base.objective + expected)
