extends "res://tools/economy_transfer.gd"
## Scripted saved orders for the export contract. Optionally search just one root after zero or one rest turn.


func _ready() -> void:
	definitions = preload("res://tools/arena_resources.gd").unit_definitions()
	var args := OS.get_cmdline_user_args()
	var start: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var pair := evaluate({"mode": "identity", "map_profile": SELF_PLAY})
	pair.merge(start)
	pair.seed = int(start.seed)
	var cells := []
	for unit in start.initial.groups[0].units:
		cells.append(unit.cell)
	pair.initial = Tactical.from_cells(cells)
	var row := {"work": {}, "decision_times_ms": {}, "simulation_usec": 1}
	for side in SIDES:
		row[side + "_actions"] = Planner.rest_orders(pair.initial, side)
		row.decision_times_ms[side] = 1
		row.work[side] = {"effective_settings": pair.roster[Arena.SENTINEL].settings,
			"interrupted": true, "refinement_stop": "", "deadline_poll": 0,
			"completed_stage": 0, "completed_usec": 1, "root_simulations": 0, "simulations": 0}
	var history := []
	history.resize(CAP)
	history.fill(row)
	if args.size() > 2 and args[2] in ["search", "after_rest"]:
		var delay := int(args[2] == "after_rest")
		var world: Dictionary = pair.initial
		if delay:
			history[0] = row.duplicate(true)
			world = PureStateSimulator.simulate_turn(world, {"terran": row.terran_actions,
				"zerg": row.zerg_actions}).next_state
		var first := row.duplicate(true)
		var orders := {}
		for index in 2:
			var side: String = SIDES[index]
			var settings: Dictionary = pair.roster[Arena.SENTINEL].settings
			var observer := GameplayAI.new()
			if delay:
				observer.observe(pair.initial, str(pair.seed), 1, side, settings)
			var view := observer.observe(world, str(pair.seed), delay + 1, side, settings)
			var result := GameplayAI.choose_actions(view, side, SIDES[1-index], settings)
			orders[side] = result.actions
			first[side + "_actions"] = result.actions
			first.work[side].completed_stage = 1
			first.work[side].root_simulations = result.diagnostics.simulations_run
			first.work[side].simulations = result.diagnostics.simulations_run
		history[delay] = first
		var next: Dictionary = PureStateSimulator.simulate_turn(world, orders).next_state
		for side in SIDES:
			row[side + "_actions"] = Planner.rest_orders(next, side)
	pair.games = []
	for index in 2:
		var game := play_game(pair, index, {"history": history})
		if game.is_empty():
			get_tree().quit(1)
			return
		pair.games.append(game)
	get_tree().quit(0 if _save(args[1], pair) else 1)
