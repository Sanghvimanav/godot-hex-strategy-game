extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Orders = preload("res://tests/test_safe_exit.gd")
const Stage = preload("res://src/simulation/stage_support.gd")
const Trade = preload("res://src/simulation/tactical_trade.gd")


static func run_all(tests: Node) -> bool:
	for fast in [true, false]:
		var side := "zerg" if fast else "terran"
		var runner := Fixtures._make_unit(1, "res://src/unit/definitions/%s.tres" % ("zergling" if fast else "marine"), Vector2i.ZERO)
		var escort := Fixtures._make_unit(2, "res://src/unit/definitions/%s.tres" % ("hydralisk" if fast else "scout"), Vector2i(-1, 0))
		var enemy := Fixtures._make_unit(3, "res://src/unit/definitions/marine.tres", Vector2i(2, 0))
		var world := {
			"hex_radius": 4, "tile_resources": {}, "command_hexes": {side: [-4, 0], "enemy": [4, 0]},
			"groups": [{"name": side, "units": [runner, escort]}, {"name": "enemy", "units": [enemy]}],
		}
		var view := GameplayAI.new().observe(world, "support", 1, side)
		var advance := Orders._order(view, 1, "fast_move" if fast else "move_short", [1, 0])
		var pool := []
		for cell in [[-1, 1], [-2, 0], [-1, -1]]:
			var move := Orders._order(view, 2, "move_short", cell)
			if advance.is_empty() or move.is_empty():
				tests._fail("invalid staging fixture")
				return false
			pool.append({"actions": [advance, move], "proposal_score": 1.0})
		var saved := view.duplicate(true)
		var original := pool.duplicate(true)
		var plan := Stage.propose(view, side, "enemy", pool)
		if plan.is_empty() or plan.steps != 1 or plan.actions.front() == advance or view != saved or pool != original:
			tests._fail("expected a one-turn escort for %s without mutating the view or pool" % side)
			return false
		var next: Dictionary = PureStateSimulator.simulate_turn(view, {side: plan.actions, "enemy": []}).next_state
		var ally: Dictionary = TurnExecutionCore.find_unit_by_id(next, 2).unit
		if not Trade._coverage(next, ally).has(Vector2i(2, 0)) or Stage.adjustment(view, next, plan.actions, plan) <= 0:
			tests._fail("staging should put the ally in firing range")
			return false
		var covered := view.duplicate(true)
		TurnExecutionCore.find_unit_by_id(covered, 2).unit.cell = ally.cell
		var win := view.duplicate(true)
		win.command_hexes.enemy = [1, 0]
		if not Stage.propose(covered, side, "enemy", pool).is_empty() or not Stage.propose(win, side, "enemy", pool).is_empty() \
				or not Stage.propose(world, side, "enemy", pool).is_empty():
			tests._fail("skip staging with cover, immediate capture, or an unfiltered world")
			return false
		var exposed: Dictionary = PureStateSimulator.simulate_turn(view, {side: pool.front().actions, "enemy": []}).next_state
		if Stage.adjustment(view, exposed, pool.front().actions, plan) >= 0:
			tests._fail("unsupported progress should cost value")
			return false
		TurnExecutionCore.find_unit_by_id(exposed, 3).unit.health -= 1
		if Stage.adjustment(view, exposed, pool.front().actions, plan) != 0:
			tests._fail("preserve productive exchanges")
			return false
	tests._pass("Zergling and Marine delay until a friendly unit can threaten the defender")
	return true
