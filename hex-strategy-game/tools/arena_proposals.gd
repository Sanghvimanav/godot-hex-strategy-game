extends Node
## Replay decisions outside benchmark timing using the recorded live settings.


func _ready() -> void:
	var definitions := []
	for file in DirAccess.get_files_at("res://src/unit/definitions"):
		if file.ends_with(".tres"):
			definitions.append(load("res://src/unit/definitions/" + file))
	var path := OS.get_cmdline_user_args()[0]
	var manifest: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path + "/manifest.json"))
	var traces := FileAccess.open(path + "/traces.jsonl", FileAccess.READ)
	for game in manifest.games:
		var world := PureStateArenaSuite.build_generated_state(
			int(game.scenario_seed), manifest.preset, manifest.map_profile
		)
		var trace: Dictionary = JSON.parse_string(traces.get_line())
		var turns := []
		for turn in trace.history:
			turns.append({"terran": turn.terran_actions, "zerg": turn.zerg_actions})
		var replay := PureStateGameRollout.replay_turns(world, "terran", "zerg", turns)
		var seat := GameplayAI.new()
		for turn in replay.history:
			var result := seat.plan_turn(
				turn.state_before, game.game_id, turn.turn, game.challenger_group,
				game.champion_group, manifest.challenger_settings
			)
			if not result.valid:
				get_tree().quit(1)
				return
			var diagnostics: Dictionary = result.diagnostics
			var plans := []
			for candidate in diagnostics.ranked_results:
				plans.append(candidate.actions)
			print("PROPOSAL ", JSON.stringify({
				"id": game.game_id, "turn": turn.turn, "plans": plans,
				"cells": diagnostics.counter_condition_cells,
				"choice": result.actions, "work": diagnostics.simulations_run,
			}))
	get_tree().quit()
