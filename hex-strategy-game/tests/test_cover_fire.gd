extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Cover = preload("res://src/simulation/cover_fire.gd")


static func _order(state: Dictionary, id: int, key: String, cell: Array) -> Dictionary:
	for order in PureStateLegalActions.get_legal_actions(state, id):
		if order.action_key == key and order.end_point == cell:
			return order
	return {}


static func run_all(tests: Node) -> bool:
	var ling := Fixtures._make_unit(1, "res://src/unit/definitions/zergling.tres", Vector2i(1, 0))
	var hydra := Fixtures._make_unit(2, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var worker := Fixtures._make_unit(3, "res://src/unit/definitions/excavator.tres", Vector2i(2, 0))
	var state := {
		"hex_radius": 3, "tile_resources": {}, "observer_group": "zerg",
		"groups": [{"name": "zerg", "units": [ling, hydra]}, {"name": "terran", "units": [worker]}],
	}
	var shot := _order(state, 2, "attack_hydralisk", [2, 0])
	var escape := _order(state, 3, "move_short", [1, 1])
	var replies := [{"actions": [escape]}]
	var pool := []
	for cell in [[0, 0], [1, -1], [2, 0], [0, 1]]:
		var move := _order(state, 1, "fast_move", cell)
		if move.is_empty() or shot.is_empty() or escape.is_empty():
			tests._fail("invalid cover fire fixture")
			return false
		pool.append({"actions": [move, shot], "proposal_score": 0.0})
	var original := [state, pool, replies].duplicate(true)
	var revised := Cover.revise(state, "zerg", pool, replies)
	if revised.size() != 4 or revised.front() != pool.front() or revised.slice(2) != pool.slice(2) \
			or original != [state, pool, replies] or revised != Cover.revise(state, "zerg", pool, replies):
		tests._fail("cover fire must preserve inputs, budget, incumbent, hunt and guard")
		return false
	var actions: Array = revised[1].actions
	if actions != [pool[2].actions[0], _order(state, 2, "attack_hydralisk", [1, 1])]:
		tests._fail("expected a legal shot covering the worker's escape from fast contact")
		return false
	var turn := PureStateSimulator.simulate_turn(state, {"zerg": actions, "terran": [escape]})
	if not TurnExecutionCore.find_unit_by_id(turn.next_state, 3).is_empty():
		tests._fail("fast contact and the covering shot should finish the healthy worker")
		return false
	var base := {"total": 0.0}
	var terminal := {"total": 10.0, "terminal": 10.0}
	if Cover.adjust(state, "zerg", actions, replies, base).total <= 0 or base.total != 0 \
			or Cover.adjust(state, "zerg", actions, replies, terminal) != terminal:
		tests._fail("only nonterminal coverage should earn credit")
		return false
	worker.health = 1
	if Cover.revise(state, "zerg", pool, replies) != pool or Cover.adjust(state, "zerg", actions, replies, base) != base:
		tests._fail("a worker killed before moving needs no covering shot")
		return false
	worker.cell = [2, 1]
	var flee := [{"actions": [_order(state, 3, "move_short", [1, 1])]}]
	if Cover.revise(state, "zerg", pool, flee)[1].actions != actions:
		tests._fail("closing to distance one should cover the escape of a wounded worker")
		return false
	worker.cell = [1, 1]
	var defend := [{"actions": [_order(state, 3, "move_short", [2, 0])]}]
	for row in pool:
		row.actions[1] = actions[1]
	if Cover.revise(state, "zerg", pool, defend) != pool:
		tests._fail("a normal mover entering an ordinary hex is not a pursuit target")
		return false
	state.command_hexes = {"zerg": [-2, 0], "terran": [2, 0]}
	var rush := Cover.revise(state, "zerg", pool, defend)
	if rush[1].actions != [pool[2].actions[0], shot]:
		tests._fail("the ranged unit should cover a late defender entering Command")
		return false
	tests._pass("cover fire follows fast contact and covers Command against late defenders")
	var shard := Fixtures._make_unit(1, "res://src/unit/definitions/shardling.tres", Vector2i.ZERO)
	var marine := Fixtures._make_unit(3, "res://src/unit/definitions/marine.tres", Vector2i(2, 0))
	state.groups[0].units = [shard, hydra]
	state.groups[1].units = [marine]
	var advance := _order(state, 1, "move_short", [1, 0])
	var support := _order(state, 2, "move_short", [1, 0])
	var hold := _order(state, 3, "attack_short", [1, 0])
	var intercept := _order(state, 3, "move_short", [1, 1])
	if advance.is_empty() or support.is_empty() or hold.is_empty() or intercept.is_empty():
		tests._fail("invalid Shardling advance fixture")
		return false
	for i in pool.size():
		pool[i] = {"actions": [advance, support], "proposal_score": 0.0, "objective_progress": 2}
	for defense in [hold, intercept]:
		var plans := [{"actions": [defense]}]
		var covered := Cover.revise(state, "zerg", pool, plans)
		var expected: Dictionary = shot if defense == hold else actions[1]
		if covered[1].actions != [advance, expected] or covered[1].objective_progress != 1 \
				or Cover.adjust(state, "zerg", covered[1].actions, plans, base).total <= 0:
			tests._fail("cover the advancing Shardling against both stationary and moving defenders")
			return false
	tests._pass("Shardling advance gets covering fire even when every proposal advances")
	shard.cell = [1, 0]
	shard.health = 2
	var exposed := _order(state, 1, "move_short", [2, 0])
	var defense := [{"actions": [hold]}]
	if exposed.is_empty() or Cover.adjust(state, "zerg", [exposed, shot], defense, base) != base:
		tests._fail("walking a worker onto a Marine must not earn a covering fire bonus")
		return false
	ling.unit_id = 4
	state.groups[0].units.append(ling)
	var pursuit := _order(state, 4, "fast_move", [2, 0])
	if pursuit.is_empty() or Cover.adjust(state, "zerg", [exposed, shot, pursuit], defense, base).total <= 0:
		tests._fail("an exposed worker must not suppress independent fast interception")
		return false
	tests._pass("worker exposure earns no bonus and preserves independent pursuit")
	return true
