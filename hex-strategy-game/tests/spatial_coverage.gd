extends Node
const Positions = preload("res://tools/tactical_puzzle_positions.gd")
const Coverage = preload("res://src/battle/ai/spatial_coverage.gd")
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")


func _ready() -> void:
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var cases := {}
	var puzzle := Positions.position("crossfire")
	cases.crossfire = _case(puzzle, "zerg", 4)
	for key in ["hidden_a", "hidden_b"]:
		var hidden := Positions.position("retreat")
		hidden.world.groups[1].units[0].cell = [3 if key == "hidden_a" else 4, 0]
		hidden.orders.zerg = Positions.Planner.rest_orders(hidden.world, "zerg")
		cases[key] = _case(hidden, "terran", 3)
	for scenario in ["retreat", "protected", "marine"]:
		var world := Positions.Tactical.opening(1)
		var own: Array = world.groups[0].units
		var enemy: Array = world.groups[1].units
		world.groups[0].units = [own[2]]
		world.groups[1].units = [enemy[0]]
		own[2].cell = [0, 0]
		enemy[0].cell = [-1, 1]
		enemy[0].health = 1
		var orders := {"terran": [_order(world, 3, "move_short")], "zerg": [_order(world, 4, "fast_move")]}
		if scenario == "protected":
			own[1].cell = [-3, 0]
			world.groups[0].units.append(own[1])
			orders.terran.append(_order(world, 2, "attack_ray"))
		elif scenario == "marine":
			own[0].cell = [-2, 0]
			world.groups[0].units.append(own[0])
			orders.terran.append(_order(world, 1, "move_short"))
		cases[scenario] = _case({"world": world, "orders": orders}, "terran", 3)
		if scenario == "retreat":
			enemy[0].cell = [-2, 1]
			orders.zerg = [_order(world, 4, "fast_move")]
			cases.late = _case({"world": world, "orders": orders}, "terran", 3)
	var file := FileAccess.open(OS.get_cmdline_user_args()[0], FileAccess.WRITE)
	file.store_string(JSON.stringify(cases))
	file.close()
	get_tree().quit()


func _case(puzzle: Dictionary, side: String, actor: int) -> Dictionary:
	var view := GameplayAI.new().observe(puzzle.world, "coverage", 1, side)
	var inputs := Inputs.from_view(view)
	var order: Dictionary = puzzle.orders[side].filter(func(a): return a.unit_id == actor)[0]
	var result := PureStateSimulator.simulate_turn(puzzle.world, puzzle.orders)
	var live := []
	var start := Time.get_ticks_usec()
	for option in inputs.legal_actions:
		live.append(Coverage.features(view, inputs, option, {}))
	return {"live": live, "names": Coverage.NAMES, "elapsed_us": Time.get_ticks_usec() - start,
		"view": view, "inputs": inputs, "order": order, "dead": result.recording.get("died_ids", [])}


func _order(world: Dictionary, uid: int, key: String) -> Dictionary:
	for action in PureStateLegalActions.get_legal_actions(world, uid):
		if action.action_key == key and action.end_point == [-1, 0]:
			return action
	return {}
