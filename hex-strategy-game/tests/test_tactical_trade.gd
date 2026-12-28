extends RefCounted

const Trade = preload("res://src/simulation/tactical_trade.gd")


static func run_all(tests: Node) -> bool:
	var state := {
		"observer_group": "a", "command_hexes": {"a": [0, -3], "b": [0, 3]},
		"groups": [
			{"name": "a", "units": [
				{"unit_id": 1, "health": 3, "cell": [0, 2]},
				{"unit_id": 2, "health": 2, "cell": [0, -2]}]},
			{"name": "b", "units": [
				{"unit_id": 3, "health": 2, "cell": [1, 2]},
				{"unit_id": 4, "health": 2, "cell": [1, 1]}]},
		],
	}
	state.groups[0].units[1].def_path = "res://src/unit/definitions/scout.tres"
	var after := state.duplicate(true)
	var base := PureStateEvaluator.evaluate_breakdown(after, "a")
	if Trade.adjust(state, "a", after, base) != base:
		tests._fail("Contact alone carries no trade penalty")
		return false
	var runner: Dictionary = after.groups[0].units[0]
	var ally: Dictionary = after.groups[0].units[1]
	runner.health -= 1
	var snapshot := [state, after, base].duplicate(true)
	var exposed := Trade.adjust(state, "a", after, base)
	if exposed.total >= base.total or [state, after, base] != snapshot or Trade.adjust(state, "b", after, base) != base:
		tests._fail("Price a free hit only for the observer and preserve inputs")
		return false
	ally.cell = [0, 1]
	ally.def_path = "res://src/unit/definitions/excavator.tres"
	if Trade.adjust(state, "a", after, base) != exposed:
		tests._fail("An adjacent worker has no legal covering attack")
		return false
	ally.def_path = "res://src/unit/definitions/zergling.tres"
	if Trade.adjust(state, "a", after, base).total <= exposed.total:
		tests._fail("A legal fast move enables passive coverage")
		return false
	ally.def_path = "res://src/unit/definitions/scout.tres"
	var covered := Trade.adjust(state, "a", after, base)
	if covered.total <= exposed.total or covered.total >= base.total:
		tests._fail("Support reduces the cost of a free hit")
		return false
	ally.effects = [{"kind": "Stun", "duration": 1}]
	state.groups[0].units[1].effects = ally.effects
	if Trade.adjust(state, "a", after, base) != exposed:
		tests._fail("Stunned allies cannot cover an advance")
		return false
	runner.cell = [0, 3]
	if Trade.adjust(state, "a", after, base).total <= covered.total:
		tests._fail("Command occupation can justify taking a hit")
		return false
	runner.cell = [0, 2]
	var enemy: Dictionary = after.groups[1].units[0]
	enemy.health = 1
	if Trade.adjust(state, "a", after, base).total <= base.total:
		tests._fail("An equal hit that creates finishing pressure is productive")
		return false
	enemy.health = 2
	enemy.effects = [{"kind": "Stun", "duration": 1}]
	var stun := Trade.adjust(state, "a", after, base)
	after.groups[1].units.remove_at(0)
	var kill := Trade.adjust(state, "a", after, base)
	if stun.total <= base.total or kill.total <= stun.total or kill.total != base.total + kill.tactical_trade:
		tests._fail("Reward a disabling exchange and prefer a confirmed kill")
		return false
	base.draw = true
	if Trade.adjust(state, "a", after, base) != base:
		tests._fail("Preserve adjudicated draws")
		return false
	tests._pass("Tactical exchanges, support and command pressure")
	return true
