extends "res://tools/economy_transfer.gd"
## Replay legal fallback orders on synthetic complete-turn holds at the cap.


func _ready() -> void:
	definitions = preload("res://tools/arena_resources.gd").unit_definitions()
	var pair := evaluate({"mode": "identity", "map_profile": "economy_command_v1"})
	pair.seed = 102
	pair.cap = 1
	pair.initial = opening(pair.seed, true)
	pair.initial.groups[1].units[0].cell = [6, 0]
	for simultaneous in [false, true]:
		if simultaneous:
			pair.initial.groups[0].units[1].cell = [-6, 0]
		var turn := {"work": {}, "decision_times_ms": {}}
		for index in 2:
			var side: String = SIDES[index]
			var settings: Dictionary = pair.roster[Arena.SENTINEL if index == 0 else "balanced"].settings
			var view := GameplayAI.new().observe(pair.initial, str(pair.seed), 1, side, settings)
			turn[side + "_actions"] = Planner.rest_orders(view, side)
			turn.decision_times_ms[side] = 1
			turn.work[side] = {"effective_settings": settings, "interrupted": true,
				"refinement_stop": "", "deadline_poll": 0, "completed_stage": 0,
				"completed_usec": 100, "root_simulations": 0, "simulations": 0}
		var game := play_game(pair, 0, {"history": [turn]})
		var reason := "simultaneous_command_hex_capture" if simultaneous else "command_hex_capture"
		if game.is_empty() or game.status != "terminal" or game.termination_reason != reason \
				or game.winner_group != ("" if simultaneous else "zerg") \
				or game.history[0].command_hex_capture_completed != {"terran": simultaneous, "zerg": true}:
			push_error("Expected " + reason + " at turn limit")
			get_tree().quit(1)
			return
	get_tree().quit(0)
