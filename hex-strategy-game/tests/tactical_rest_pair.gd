extends "res://tools/economy_transfer.gd"
## Scripted saved orders for the export contract. No search or comparisons.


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
	pair.games = []
	for index in 2:
		var game := play_game(pair, index, {"history": history})
		if game.is_empty():
			get_tree().quit(1)
			return
		pair.games.append(game)
	get_tree().quit(0 if _save(args[1], pair) else 1)
