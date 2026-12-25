extends Node
## Offline replay of the Balanced games in human_playtest_v1 (#77).
## The wrapper supplies the frozen runtime. Never import player orders into search.

const TUTORIAL := "arena-playtest-s1701-terran-handwritten-1788887040"
const SCORE_TOLERANCE := 1e-8


func _ready() -> void:
	call_deferred("_run")


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 3:
		push_error("Use run_human_playtest_benchmark.sh")
		get_tree().quit(1)
		return
	var games := _read_games(args[0])
	if games.size() != 7:
		push_error("Expected all seven registered balanced-seven trace hashes")
		get_tree().quit(1)
		return

	# Keep strong references across turns. Reloading unit resources per simulation
	# dominates the cost of these small positions.
	var definitions := []
	for file in DirAccess.get_files_at("res://src/unit/definitions"):
		if file.ends_with(".tres"):
			definitions.append(load("res://src/unit/definitions/" + file))

	var decisions := FileAccess.open(args[1].path_join("decisions.jsonl"), FileAccess.WRITE)
	if decisions == null:
		get_tree().quit(1)
		return
	var tutorial := 0
	var scored := 0
	var differences := 0
	for game in games:
		if game.game_id == TUTORIAL:
			tutorial += game.turns.size()
			continue
		for turn in game.turns:
			var row := _evaluate_turn(game, turn)
			if row.is_empty():
				push_error("Search failed on %s turn %d" % [game.game_id, turn.turn])
				get_tree().quit(1)
				return
			if not row.actions_match or absf(row.recorded_worst - row.replayed_worst) > SCORE_TOLERANCE:
				differences += 1
				print("Mismatch ", JSON.stringify(row))
			decisions.store_line(JSON.stringify(row))
			scored += 1
	decisions.close()
	var summary := {
		"benchmark_id": "human_playtest_v1", "rules_version": args[2],
		"pool": "development", "training_allowed": false, "confirmation_allowed": false,
		"games": games.size(), "tutorial_turns": tutorial, "scored_decisions": scored,
		"differences": differences, "score_tolerance": SCORE_TOLERANCE,
	}
	var manifest := FileAccess.open(args[1].path_join("manifest.json"), FileAccess.WRITE)
	if manifest == null:
		get_tree().quit(1)
		return
	manifest.store_line(JSON.stringify(summary, "  "))
	manifest.close()
	print(JSON.stringify(summary))
	get_tree().quit(0 if tutorial == 5 and scored == 35 and differences == 0 else 1)


func _evaluate_turn(game: Dictionary, turn: Dictionary) -> Dictionary:
	var choice := GameplayAI.choose_actions(turn.state_before, game.ai_group, game.human_group, turn.ai_settings)
	if not choice.valid:
		return {}
	return {
		"seed": game.source.scenario_seed, "ai_group": game.ai_group, "turn": turn.turn,
		"actions_match": JSON.stringify(choice.actions) == JSON.stringify(turn.ai_actions),
		"recorded_worst": turn.ai_diagnostics.best_worst_case_score,
		"replayed_worst": choice.diagnostics.best_worst_case_score,
		"simulations": choice.diagnostics.simulations_run,
		"elapsed_ms": choice.diagnostics.elapsed_ms,
	}


func _read_games(root: String) -> Array:
	var registry = JSON.parse_string(FileAccess.get_file_as_string("res://tools/known_datasets.json"))
	var expected := []
	for dataset in registry.datasets:
		if dataset.source_id == "balanced-seven" and dataset.pool == "development" and not dataset.get("training", false):
			expected = dataset.trace_sha256.duplicate()
	var games := []
	for directory in DirAccess.get_directories_at(root):
		var path := root.path_join(directory).path_join("trace.json")
		if not FileAccess.file_exists(path):
			continue
		var digest := FileAccess.get_sha256(path)
		if digest in expected:
			expected.erase(digest)
			games.append(_restore_integers(JSON.parse_string(FileAccess.get_file_as_string(path))))
	return games if expected.is_empty() else []


# JSON numbers decode as floats, including unit IDs and board coordinates.
func _restore_integers(value: Variant) -> Variant:
	if value is Dictionary or value is Array:
		for key in (value.keys() if value is Dictionary else range(value.size())):
			value[key] = _restore_integers(value[key])
	elif value is float and value == floor(value):
		return int(value)
	return value
