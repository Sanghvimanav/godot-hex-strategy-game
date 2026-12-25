extends Node
## Offline replay of the Balanced games in human_playtest_v1 (#77).
## The wrapper supplies the frozen runtime. Never import player orders into search.

const TUTORIAL := "arena-playtest-s1701-terran-handwritten-1788887040"
const SCORE_TOLERANCE := 1e-8
const DOWNSIDE_TOLERANCE := 0.10 # Historical #77, raw evaluator points.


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
	var state: Dictionary = turn.state_before
	var wider: Dictionary = turn.ai_settings.duplicate(true)
	wider.opponent_max_plans = 8
	var live8 := GameplayAI.choose_actions(state, game.ai_group, game.human_group, wider)
	if not live8.valid:
		return {}
	var source := PureStatePlans.get_candidate_plans(
		state, game.human_group, turn.ai_settings.opponent_max_actions_per_unit,
		4 * PureStateOpponentResponseSearch.SOURCE_POOL_MULTIPLIER, true
	)
	var retained := _reply_indices(state, game.human_group, source, 4)
	var retained5 := _reply_indices(state, game.human_group, source, 5)
	var retained8 := _reply_indices(state, game.human_group, source, 8)
	if retained.size() != 4 or retained8.size() != 8 or -1 in retained or -1 in retained8:
		return {}
	var plans := []
	var source_safe := 0
	var own: Array = choice.diagnostics.ranked_results
	for candidate in own:
		var scores := []
		for reply in source:
			scores.append(_score(game, state, candidate.actions, reply.actions))
		if not _eliminated(scores.min()):
			source_safe += 1
		plans.append({
			"source_scores": scores, "source_worst": scores.min(),
			"worst8": _subset(scores, retained8).min(),
			"worst4": _subset(scores, retained).min(),
			"live_responses": candidate.responses_considered,
		})
	if _pick(own, plans, retained) != 0 or own[0].actions != choice.actions:
		return {}
	var original := PureStatePlanIntents.select_opponent_candidates(state, game.human_group, source, 4)
	var revised := DistinctThreats.select(state, original, source, own)
	var orders := source.map(func(reply): return reply.actions)
	var indices := revised.map(func(reply): return orders.find(reply.actions))
	if -1 in indices or -1 in retained5 or retained5.size() != 5:
		return {}
	var fixed4 := _pick(own, plans, indices)
	var fixed5 := _pick(own, plans, retained5)
	var fixed8 := _pick(own, plans, retained8)
	var all_replies := _pick(own, plans, range(source.size()))

	# Only now reveal orders. They cannot affect either search or matrix ranking.
	var best_actual := -INF
	var survivors := 0
	for i in own.size():
		var plan: Dictionary = plans[i]
		plan.actual = _score(game, state, own[i].actions, turn.human_actions)
		plan.coverage = _coverage(plan)
		best_actual = maxf(best_actual, plan.actual)
		if not _eliminated(plan.actual):
			survivors += 1
	var regret: float = best_actual - plans[0].actual
	var live_score := _score(game, state, live8.actions, turn.human_actions)
	return {
		"source_safe_options": source_safe,
		"distinct": _comparison(plans, indices, fixed4),
		"width5": _comparison(plans, retained5, fixed5),
		"width8": _comparison(plans, retained8, fixed8),
		"surviving_options": survivors, "regret": regret,
		"attribution": _attribution(plans[0], survivors, regret),
		"live8": {
			"worst": live8.diagnostics.best_worst_case_score,
			"changed": live8.actions != choice.actions,
			"actual": live_score, "eliminated": _eliminated(live_score),
			"simulations": live8.diagnostics.simulations_run,
			"elapsed_ms": live8.diagnostics.elapsed_ms,
			"source_count": live8.diagnostics.opponent_source_candidates,
			"plan_index": own.map(func(c): return c.actions).find(live8.actions),
		},
		"fixed8": fixed8, "all_replies": all_replies, "retained8": retained8,
		"eliminated": _eliminated(plans[0].actual),
		"plans": plans, "retained4": retained,
		"seed": game.source.scenario_seed, "ai_group": game.ai_group, "turn": turn.turn,
		"actions_match": JSON.stringify(choice.actions) == JSON.stringify(turn.ai_actions),
		"recorded_worst": turn.ai_diagnostics.best_worst_case_score,
		"replayed_worst": choice.diagnostics.best_worst_case_score,
		"simulations": choice.diagnostics.simulations_run,
		"elapsed_ms": choice.diagnostics.elapsed_ms,
	}


# Use the original action to measure threat recognition independently of reranking.
func _comparison(plans: Array, indices: Array, pick: int) -> Dictionary:
	var worst: float = _subset(plans[0].source_scores, indices).min()
	return {
		"indices": indices, "pick": pick, "original_worst": worst,
		"covered": _covers(worst, plans[0].actual),
		"eliminated": _eliminated(plans[pick].actual),
		"complete_cells": plans.size() * indices.size(),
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


func _reply_indices(state: Dictionary, group: String, source: Array, width: int) -> Array:
	var actions := source.map(func(plan): return plan.actions)
	var indices := []
	for reply in PureStatePlanIntents.select_opponent_candidates(state, group, source, width):
		indices.append(actions.find(reply.actions))
	return indices


func _subset(scores: Array, indices: Array) -> Array:
	return indices.map(func(i): return scores[i])


func _score(game: Dictionary, state: Dictionary, own: Array, enemy: Array) -> float:
	var result := PureStateSimulator.simulate_turn(state, {game.ai_group: own, game.human_group: enemy})
	return PureStateEvaluator.evaluate(result.next_state, game.ai_group)


# Frozen 4550cd3 reserves the terminal component for elimination alone.
func _eliminated(score: float) -> bool:
	return score < -PureStateEvaluator.TERMINAL_WEIGHT / 2


func _pick(own: Array, plans: Array, indices: Array) -> int:
	var best := {}
	for i in own.size():
		var scores := _subset(plans[i].source_scores, indices)
		var result := {
			"index": i, "actions": own[i].actions, "proposal_score": own[i].proposal_score,
			"worst_case_score": scores.min(),
			"average_score": scores.reduce(func(a, b): return a + b) / scores.size(),
		}
		if best.is_empty() or PureStateOpponentResponseSearch._own_result_before(result, best):
			best = result
	return best.index


func _covers(worst: float, actual: float) -> bool:
	if _eliminated(actual):
		return _eliminated(worst)
	return worst <= actual + DOWNSIDE_TOLERANCE


func _coverage(plan: Dictionary) -> String:
	if _covers(plan.worst4, plan.actual):
		return "covered"
	if _covers(plan.source_worst, plan.actual):
		return "discarded_reply"
	return "missing_reply"


func _attribution(selected: Dictionary, survivors: int, regret: float) -> String:
	if survivors == 0:
		return "missing_own_option"
	if regret <= DOWNSIDE_TOLERANCE:
		return "no_regret"
	if selected.coverage == "covered":
		return "unresolved_ranking_regret"
	return selected.coverage
