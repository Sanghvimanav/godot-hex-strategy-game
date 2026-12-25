extends Node
## Revisit turn one outside benchmark timing using the recorded live settings.


func _ready() -> void:
	var definitions := []
	for file in DirAccess.get_files_at("res://src/unit/definitions"):
		if file.ends_with(".tres"):
			definitions.append(load("res://src/unit/definitions/" + file))
	var path := OS.get_cmdline_user_args()[0]
	var manifest: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	for game in manifest.games:
		var world := PureStateArenaSuite.build_generated_state(
			int(game.scenario_seed), manifest.preset, manifest.map_profile
		)
		PureStateCommandHexRules.ensure_command_hexes(world, "terran", "zerg")
		var result := GameplayAI.new().plan_turn(
			world, game.game_id, 1, game.challenger_group, game.champion_group,
			manifest.challenger_settings
		)
		if not result.valid:
			get_tree().quit(1)
			return
		var diagnostics: Dictionary = result.diagnostics
		var plans := []
		for candidate in diagnostics.ranked_results:
			plans.append(candidate.actions)
		print("OPENING ", JSON.stringify({
			"id": game.game_id, "plans": plans, "cells": diagnostics.counter_condition_cells,
			"choice": result.actions, "work": diagnostics.simulations_run,
		}))
	get_tree().quit()
