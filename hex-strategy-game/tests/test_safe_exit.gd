extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const SafeExit = preload("res://src/simulation/safe_exit.gd")


static func run_all(tests: Node) -> bool:
	var hydra := Fixtures._make_unit(1, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var marine := Fixtures._make_unit(2, "res://src/unit/definitions/marine.tres", Vector2i(0, 1))
	var scout := Fixtures._make_unit(3, "res://src/unit/definitions/scout.tres", Vector2i(-1, 1))
	hydra.health = 1
	var world := {
		"hex_radius": 3, "tile_resources": {},
		"groups": [{"name": "zerg", "units": [hydra]}, {"name": "terran", "units": [marine, scout]}],
	}
	var view := GameplayAI.new().observe(world, "escape", 1, "zerg")
	var legal := PureStateLegalActions.get_legal_actions(view, 1)
	var pool := []
	for cell in [[0, 1], [1, 0], [-1, 1]]:
		pool.append({"actions": [_order(view, 1, "move_short", cell)], "proposal_score": 0.0})
	var advance := _order(view, 2, "move_short", [1, 0])
	var shot := _order(view, 3, "attack_ray", [0, -1])
	if advance.is_empty() or shot.is_empty() or pool.any(func(row): return row.actions[0] not in legal):
		tests._fail("invalid escape fixture")
		return false
	var replies := [{"actions": [advance, shot]}]
	var original := pool.duplicate(true)
	var revised := SafeExit.revise(view, "zerg", pool, replies)
	if pool != original or revised.size() != 3 or revised.front() != pool.front() or revised.back() != pool.back():
		tests._fail("escape must preserve input, incumbent, final slot and budget")
		return false
	var move: Dictionary = revised[1].actions[0]
	if move not in legal or move.action_key != "move_short" or move.end_point in [[0, 1], [1, 0], [0, -1], [-1, 1]]:
		tests._fail("escape must avoid stationary contact, moving contact, modeled shot and duplicate plans")
		return false
	for threat in [advance, shot]:
		var exposed := _order(view, 1, "move_short", threat.end_point)
		var pair := [{"actions": [exposed], "proposal_score": 0.0}, pool.back()]
		if SafeExit.revise(view, "zerg", pair, []) != pair or SafeExit.revise(view, "zerg", pair, replies) == pair:
			tests._fail("modeled fire or projected passive contact should independently trigger escape")
			return false
	for response in [[], [advance, shot]]:
		var turn := PureStateSimulator.simulate_turn(view, {"zerg": [move], "terran": response})
		if TurnExecutionCore.find_unit_by_id(turn.next_state, 1).is_empty():
			tests._fail("escape should survive both the stationary and projected reply")
			return false
	if SafeExit.revise(view, "zerg", pool, replies) != revised or SafeExit.revise(world, "zerg", pool, replies) != pool:
		tests._fail("escape must be deterministic and require an observation")
		return false
	var reload_order := _order(view, 1, "reload", [0, 0])
	var firing := _order(view, 1, "attack_hydralisk", [0, 2])
	var cover := [ {"actions": [reload_order], "proposal_score": 0.0}, pool[1],
		{"actions": [firing], "proposal_score": 0.0}, pool[2], pool[0] ]
	var aimed := _order(view, 3, "attack_ray", [0, 0])
	if reload_order.is_empty() or firing.is_empty() or aimed.is_empty():
		tests._fail("invalid stationary escape fixture")
		return false
	var result := SafeExit.revise(view, "zerg", cover, [{"actions": [aimed]}])
	if result[2] == cover[2] or result[1] != cover[1] or result[-2] != cover[-2]:
		tests._fail("replace the repeated exposed position before cover or pursuit")
		return false
	hydra.health = 2
	view = GameplayAI.new().observe(world, "escape", 1, "zerg")
	if SafeExit.revise(view, "zerg", pool, replies + replies) != pool:
		tests._fail("duplicate replies must not turn a single hit into lethal damage")
		return false
	var ling := Fixtures._make_unit(2, "res://src/unit/definitions/zergling.tres", Vector2i(0, 1))
	world.groups[1].units = [ling, scout]
	hydra.health = 1
	view = GameplayAI.new().observe(world, "fast", 1, "zerg")
	var rush := _order(view, 2, "fast_move", [0, 0])
	var targeted := _order(view, 3, "attack_ray", [0, 1])
	if rush.is_empty() or targeted.is_empty() or SafeExit.revise(view, "zerg", pool, []) != pool:
		tests._fail("a normal move lands after a stationary fast passive")
		return false
	var attack := [{"actions": [rush, targeted]}]
	var lethal := PureStateSimulator.simulate_turn(view, {"zerg": [move], "terran": [rush, targeted]})
	if not TurnExecutionCore.find_unit_by_id(lethal.next_state, 1).is_empty() or SafeExit.revise(view, "zerg", pool, attack) != pool:
		tests._fail("normal movement cannot dodge lethal fast contact on the origin")
		return false
	hydra.health = 2
	view = GameplayAI.new().observe(world, "fast", 1, "zerg")
	if SafeExit.revise(view, "zerg", pool, attack) == pool:
		tests._fail("surviving fast contact still allows dodging the later shot")
		return false
	tests._pass("wounded unit can escape passive contact and modeled fire")
	return true


static func _order(state: Dictionary, id: int, key: String, cell: Array) -> Dictionary:
	for order in PureStateLegalActions.get_legal_actions(state, id):
		if order.action_key == key and order.end_point == cell:
			return order
	return {}
