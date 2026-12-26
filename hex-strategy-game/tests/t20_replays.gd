extends Node
## Standalone historical replay check. No planner, timing or arena dispatch.


func _ready() -> void:
	var definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var directory := OS.get_cmdline_user_args()[0]
	var ok := true
	for arm in ["control", "selective"]:
		var path := directory.path_join("retreat-" + str(arm) + ".json")
		if not FileAccess.file_exists(path) or not _check_arm(path, arm):
			printerr("Invalid replay evidence: ", path)
			ok = false
	get_tree().quit(0 if ok else 1)


func _check_arm(path: String, arm: String) -> bool:
	var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	var seeds := {2: 630000, 10: 630004, 12: 630005}
	var expected := "zerg" if arm == "control" else "terran"
	for game in data.games:
		var line := int(game.line)
		if seeds.get(line) != int(game.seed) or game.winner != expected:
			return false
		seeds.erase(line)
		var world := PureStateArenaSuite.build_generated_state(int(game.seed), data.preset, data.map_profile)
		var result := PureStateGameRollout.replay_turns(world, "terran", "zerg", game.orders)
		if (not result.valid or result.status != "terminal" or result.winner != expected
				or result.turns_played != game.orders.size() or result.termination_reason != game.reason):
			return false
		print(arm, " ", game.id, " ", result.turns_played, " ", result.winner, " ", result.termination_reason)
	return seeds.is_empty()
