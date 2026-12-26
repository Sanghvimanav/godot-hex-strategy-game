extends RefCounted
## Contract and parity tests for the canonical gameplay AI entry point.

const GameplayAI = preload("res://src/battle/ai/gameplay_ai.gd")
const PureStateOpponentResponseSearch = preload("res://src/simulation/pure_state_opponent_response_search.gd")
const PureStatePolicyExploration = preload("res://src/simulation/pure_state_policy_exploration.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")


static func run_all(tests: Node) -> bool:
	var ok := true
	ok = _test_selective_threat(tests) and ok
	ok = _test_selective_capture(tests) and ok
	ok = _test_depth_budget(tests) and ok
	ok = _test_fog(tests) and ok
	ok = _test_no_sight(tests) and ok
	ok = _test_sighting_memory(tests) and ok
	ok = _test_handwritten_entry_point_matches_existing_search(tests) and ok
	ok = _test_explored_choice_trace(tests) and ok
	ok = _test_policy_exploration_is_seeded_and_near_best_only(tests) and ok
	ok = _test_neural_evaluator_requires_explicit_checkpoint(tests) and ok
	ok = _test_unsupported_evaluator_fails_closed(tests) and ok
	ok = _test_unsupported_exploration_profile_fails_closed(tests) and ok
	return ok


static func _test_handwritten_entry_point_matches_existing_search(tests: Node) -> bool:
	tests._log("test_gameplay_ai: canonical entry point preserves handwritten search behavior")
	var state := _one_hp_zergling_vs_marine_state()
	var before := state.duplicate(true)
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	var direct := PureStateOpponentResponseSearch.search(state, "zerg", "terran", 8, 4, 8, 4)
	var decision := GameplayAI.choose_actions(state, "zerg", "terran", settings)

	if not bool(direct.get("valid", false)) or not bool(decision.get("valid", false)):
		tests._fail("direct search and gameplay entry point should both return valid decisions")
		return false
	if state != before:
		tests._fail("gameplay AI must not mutate its source state")
		return false
	if decision.get("actions", []) != direct.get("best_actions", []):
		tests._fail("entry point must preserve the current handwritten action choice")
		return false
	if str(decision.get("policy", "")) != GameplayAI.POLICY_OPPONENT_RESPONSE:
		tests._fail("decision should identify the selected policy")
		return false
	if str(decision.get("evaluator", "")) != GameplayAI.EVALUATOR_HANDWRITTEN:
		tests._fail("decision should identify the selected evaluator")
		return false
	var diagnostics: Dictionary = decision.get("diagnostics", {})
	if diagnostics.get("best_actions", []) != decision.get("actions", []):
		tests._fail("greedy default must preserve the search winner exactly")
		return false
	if diagnostics.get("selected_actions", []) != decision.get("actions", []):
		tests._fail("diagnostics should expose the final selected actions")
		return false
	if str(diagnostics.get("evaluator", "")) != GameplayAI.EVALUATOR_HANDWRITTEN:
		tests._fail("search diagnostics should identify the leaf evaluator")
		return false
	var exploration: Dictionary = diagnostics.get("exploration", {})
	if bool(exploration.get("explored", true)) or int(exploration.get("selected_rank", -1)) != 0:
		tests._fail("default gameplay settings must remain rank-0 deterministic")
		return false
	if int(diagnostics.get("simulations_run", 0)) <= 0:
		tests._fail("entry point should preserve runtime/search diagnostics")
		return false

	tests._pass("one entry point preserves current actions and diagnostics")
	return true


static func _test_explored_choice_trace(tests: Node) -> bool:
	var state := _one_hp_zergling_vs_marine_state()
	state.groups[0].units[0].cell = [-4, 0]
	state.command_hexes = {"zerg": [-5, 0], "terran": [4, 0]}
	var settings := GameplayAI.handwritten_settings(4, 2, 4, 2)
	settings.trace_replacements = true
	settings.distinct_threats = true
	settings.exploration_profile = PureStatePolicyExploration.PROFILE_EXPLORE
	settings.exploration_seed = 2
	var decision := GameplayAI.choose_actions(state, "zerg", "terran", settings)
	var trace: Dictionary = decision.diagnostics.replacement_trace
	if trace.selected_rank != 1 or trace.selected_rank != decision.diagnostics.exploration.selected_rank:
		tests._fail("seeded exploration should select the second plan")
		return false
	var row: Dictionary = trace.ranked[trace.selected_rank]
	if trace.selected_actions != decision.actions or trace.selected_actions != row.actions \
			or trace.selected_score != row.worst_case_score or trace.selected_score == trace.ranked[0].worst_case_score:
		tests._fail("trace must report the explored plan and its score")
		return false
	tests._pass("exploration trace follows the non-greedy decision")
	return true


static func _test_policy_exploration_is_seeded_and_near_best_only(tests: Node) -> bool:
	tests._log("test_gameplay_ai: exploration is deterministic and never samples far-below-best plans")
	var state := _one_hp_zergling_vs_marine_state()
	var fake_search := {
		"ranked_results": [
			{"actions": [{"unit_id": 1, "action_key": "best"}], "worst_case_score": 100.0, "average_score": 105.0, "proposal_score": 10.0, "intent": "commit"},
			{"actions": [{"unit_id": 1, "action_key": "near"}], "worst_case_score": 70.0, "average_score": 80.0, "proposal_score": 9.0, "intent": "reposition"},
			{"actions": [{"unit_id": 1, "action_key": "edge"}], "worst_case_score": 25.0, "average_score": 40.0, "proposal_score": 8.0, "intent": "hold"},
			{"actions": [{"unit_id": 1, "action_key": "bad"}], "worst_case_score": -200.0, "average_score": -150.0, "proposal_score": 7.0, "intent": "disengage"},
		],
	}
	var saw_alternative := false
	for seed in range(1, 129):
		var selected := PureStatePolicyExploration.select_result(
			fake_search,
			state,
			"zerg",
			PureStatePolicyExploration.PROFILE_LIGHT,
			seed
		)
		var again := PureStatePolicyExploration.select_result(
			fake_search,
			state,
			"zerg",
			PureStatePolicyExploration.PROFILE_LIGHT,
			seed
		)
		if selected != again:
			tests._fail("same state/profile/seed must select the same policy result")
			return false
		var rank := int(selected.get("selected_rank", -1))
		if rank < 0 or rank > 2:
			tests._fail("light exploration must stay inside the top-three near-best prefix, got rank %d" % rank)
			return false
		if float(selected.get("selected_worst_case_score", -9999.0)) < 20.0:
			tests._fail("light exploration sampled outside its 80-point worst-case margin")
			return false
		if bool(selected.get("explored", false)):
			saw_alternative = true
			if rank == 0:
				tests._fail("an exploration event must actually choose a non-best plan")
				return false
	if not saw_alternative:
		tests._fail("light exploration should produce at least one alternate plan across many deterministic seeds")
		return false
	tests._pass("exploration is reproducible and constrained to near-best plans")
	return true


static func _test_neural_evaluator_requires_explicit_checkpoint(tests: Node) -> bool:
	tests._log("test_gameplay_ai: neural evaluator is explicit and fails closed without a checkpoint")
	var state := _one_hp_zergling_vs_marine_state()
	var decision := GameplayAI.choose_actions(state, "zerg", "terran", {
		"evaluator": GameplayAI.EVALUATOR_NEURAL,
	})
	if bool(decision.get("valid", true)):
		tests._fail("neural mode without explicit evaluator settings must not silently fall back")
		return false
	if str(decision.get("error", "")) != "neural_checkpoint_required":
		tests._fail("missing neural checkpoint should return a stable explicit error")
		return false
	if not (decision.get("actions", []) as Array).is_empty():
		tests._fail("failed neural decisions must not return partial actions")
		return false
	tests._pass("neural evaluation is opt-in and fail-closed")
	return true


static func _test_unsupported_evaluator_fails_closed(tests: Node) -> bool:
	tests._log("test_gameplay_ai: unsupported evaluator fails closed")
	var state := _one_hp_zergling_vs_marine_state()
	var decision := GameplayAI.choose_actions(state, "zerg", "terran", {
		"evaluator": "oracle",
	})
	if bool(decision.get("valid", true)):
		tests._fail("an evaluator that is not integrated must not silently use another implementation")
		return false
	if str(decision.get("error", "")) != "unsupported_evaluator":
		tests._fail("unsupported evaluator should return an explicit stable error")
		return false
	if not (decision.get("actions", []) as Array).is_empty():
		tests._fail("failed decisions must not return partial actions")
		return false
	tests._pass("unknown evaluator modes remain fail-closed")
	return true


static func _test_unsupported_exploration_profile_fails_closed(tests: Node) -> bool:
	tests._log("test_gameplay_ai: unsupported exploration profile fails closed")
	var state := _one_hp_zergling_vs_marine_state()
	var decision := GameplayAI.choose_actions(state, "zerg", "terran", {
		"exploration_profile": "wild_random",
	})
	if bool(decision.get("valid", true)):
		tests._fail("unknown exploration profiles must not silently change gameplay policy")
		return false
	if str(decision.get("error", "")) != "unsupported_exploration_profile":
		tests._fail("unknown exploration profile should return a stable explicit error")
		return false
	tests._pass("exploration remains opt-in and fail-closed")
	return true


static func _one_hp_zergling_vs_marine_state() -> Dictionary:
	return {
		"scenario_id": "gameplay_ai_parity",
		"hex_radius": 5,
		"groups": [
			{"name": "zerg", "resources": {}, "units": [
				_make_unit(1, "res://src/unit/definitions/zergling.tres", Vector2i(-2, 0), 1),
			]},
			{"name": "terran", "resources": {}, "units": [
				_make_unit(2, "res://src/unit/definitions/marine.tres", Vector2i(0, 0)),
			]},
		],
		"tile_resources": {},
	}


static func _make_unit(
	unit_id: int,
	def_path: String,
	cell: Vector2i,
	health_override: int = -1
) -> Dictionary:
	var def_dict := TurnExecutionCore.get_unit_def(def_path)
	var max_health := int(def_dict.get("max_health", 2))
	var max_energy := int(def_dict.get("max_energy", 0))
	var start_energy := int(def_dict.get("start_energy", max_energy))
	return {
		"unit_id": unit_id,
		"def_path": def_path,
		"cell": [cell.x, cell.y],
		"health": max_health if health_override < 0 else health_override,
		"max_health": max_health,
		"energy": start_energy,
		"max_energy": max_energy,
		"effects": [],
		"is_active": true,
	}


static func _test_fog(tests: Node) -> bool:
	var world := _one_hp_zergling_vs_marine_state()
	world.command_hexes = {"zerg": [-5, 0], "terran": [5, 0]}
	world.groups[0].resources = {"minerals": 3}
	var hidden := _make_unit(3, "res://src/unit/definitions/marine.tres", Vector2i(1, 0))
	world.groups[1].units.append(hidden)
	world.tile_resources = {"-2,0": 2, "1,0": 9}
	var before := world.duplicate(true)
	var settings := GameplayAI.handwritten_settings(4, 2, 4, 2)
	settings.exploration_profile = PureStatePolicyExploration.PROFILE_LIGHT
	settings.exploration_seed = 27
	var ai := GameplayAI.new()
	var result: Dictionary = ai.plan_turn(world, "first", 1, "zerg", "terran", settings)
	var view: Dictionary = result.observation
	if not result.valid or view.groups[1].units.size() != 1 or view.groups[1].units[0].unit_id != 2 \
			or view.groups[0].resources != {"minerals": 3} or view.tile_resources != {"-2,0": 2} \
			or view.command_hexes != world.command_hexes or before != world:
		tests._fail("Only the marine at sight range two and visible resources should enter planning")
		return false
	for change in ["hidden", "resources", "orders", "hints"]:
		var candidate := world.duplicate(true)
		var options := settings.duplicate(true)
		match change:
			"hidden":
				candidate.groups[1].units[1].cell = [5, 0]
				candidate.groups[1].units[1].health = 1
			"resources":
				candidate.groups[1].resources = {"minerals": 100}
				candidate.tile_resources["1,0"] = 0
			"orders":
				var order := {"unit_id": 2, "action_key": "rest"}
				candidate.groups[1].units[0].planned_action = order
				candidate.player_actions = {"terran": [order]}
				options.fixed_other_group_actions = candidate.player_actions
			"hints":
				candidate.enemy_count = 42
				candidate.scenario_id = "arena_duel_s999"
				candidate.groups[0].units[0].legal_options = [{"action_key": "rest"}]
		var paired := GameplayAI.new().plan_turn(candidate, "first", 1, "zerg", "terran", options)
		if not paired.valid or paired.observation != view or paired.actions != result.actions \
				or paired.settings != result.settings or paired.diagnostics.simulations_run != result.diagnostics.simulations_run \
				or paired.diagnostics.ranked_results != result.diagnostics.ranked_results:
			tests._fail("Private %s must not enter seeded planning" % change)
			return false
	world.groups[1].units[0].cell = [0, 1]
	var changed := GameplayAI.new().plan_turn(world, "first", 1, "zerg", "terran", settings)
	if not changed.valid or changed.observation == view or changed.diagnostics.ranked_results == result.diagnostics.ranked_results:
		tests._fail("Removing the visible opponent must change the search results")
		return false
	if changed.diagnostics.best_worst_evaluation_breakdown.terminal != 0.0:
		tests._fail("An empty field of view cannot prove elimination on a command map")
		return false
	tests._pass("Only observable changes affect seeded gameplay planning")
	return true


static func _test_sighting_memory(tests: Node) -> bool:
	var ai := GameplayAI.new()
	var world := _one_hp_zergling_vs_marine_state()
	var settings := GameplayAI.handwritten_settings(3, 2, 3, 2)
	var first := ai.plan_turn(world, "first", 1, "zerg", "terran", settings)
	world.groups[1].units[0].cell = [4, 0]
	var second := ai.plan_turn(world, "first", 2, "zerg", "terran", settings)
	if not second.valid or not second.observation.groups[1].units.is_empty() \
			or second.observation.get("last_seen", {}).get(2) != {"turn": 1, "unit": first.observation.groups[1].units[0]}:
		tests._fail("Losing sight must preserve only the old sighting outside the live board")
		return false
	if second.diagnostics.best_worst_evaluation_breakdown.terminal != 0.0:
		tests._fail("An empty field of view cannot prove elimination on an ordinary map")
		return false
	var other := GameplayAI.new()
	other.plan_turn(_one_hp_zergling_vs_marine_state(), "paired", 1, "zerg", "terran", settings)
	world.groups[1].units.clear()
	var paired := other.plan_turn(world, "paired", 2, "zerg", "terran", settings)
	if paired.observation != second.observation or paired.diagnostics.ranked_results != second.diagnostics.ranked_results:
		tests._fail("A disappearance outside sight must not change memory or search")
		return false
	var fresh := ai.plan_turn(world, "second", 2, "zerg", "terran", settings)
	if not fresh.observation.last_seen.is_empty():
		tests._fail("A new match must start without prior sightings")
		return false
	tests._pass("Sighting memory expires between matches")
	return true


static func _test_no_sight(tests: Node) -> bool:
	var world := _one_hp_zergling_vs_marine_state()
	world.groups[0].units = [_make_unit(1, "res://src/unit/definitions/mage.tres", Vector2i(-4, 0))]
	world.groups[1].units[0].cell = [4, 0]
	world.tile_resources = {"4,0": 7}
	var turn := GameplayAI.new().plan_turn(world, "no-fog", 1, "zerg", "terran", GameplayAI.handwritten_settings(2, 1, 2, 1))
	if not turn.valid or turn.observation.groups[1].units.size() != 1 or turn.observation.tile_resources != world.tile_resources:
		tests._fail("A seat without positive sight should see the full map")
		return false
	tests._pass("No positive sight disables fog for AI seats")
	return true


static func forced_threat() -> Dictionary:
	var state := _one_hp_zergling_vs_marine_state()
	var spire := "res://src/unit/definitions/spire.tres"
	state.groups[0].units = [_make_unit(1, spire, Vector2i(-1, 0), 2)]
	state.groups[1].units = [_make_unit(2, spire, Vector2i(1, 0))]
	return state


static func _test_selective_threat(tests: Node) -> bool:
	var state := forced_threat()
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	settings.selective_depth = true
	var search: Dictionary = GameplayAI.new().plan_turn(state, "forced", 1, "zerg", "terran", settings).diagnostics
	if search.best_worst_evaluation_breakdown.terminal >= 0 or search.best_worst_next_state.groups[0].units[0].health != 1:
		tests._fail("Second volley must eliminate the immobile spire while the first-turn replay retains one HP")
		return false
	tests._pass("Selective continuation recognizes the second lethal volley")
	return true


static func capture_race() -> Dictionary:
	var state := _one_hp_zergling_vs_marine_state()
	var marine := "res://src/unit/definitions/marine.tres"
	state.hex_radius = 2
	state.command_hexes = {"zerg": [2, 0], "terran": [-2, 0]}
	state.groups[0].units = [_make_unit(1, marine, Vector2i(-1, 0))]
	state.groups[1].units = [_make_unit(2, marine, Vector2i(1, 0))]
	return state


static func _test_selective_capture(tests: Node) -> bool:
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	settings.selective_depth = true
	var search: Dictionary = GameplayAI.new().plan_turn(capture_race(), "race", 1, "zerg", "terran", settings).diagnostics
	if not search.best_worst_evaluation_breakdown.draw or search.best_worst_next_state.has("turn_outcome"):
		tests._fail("Both marines entering now and holding next turn should project a draw only after the hold")
		return false
	tests._pass("Selective continuation projects simultaneous command holds")
	return true


static func _test_depth_budget(tests: Node) -> bool:
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 8)
	settings.selective_depth = true
	var state := forced_threat()
	var search: Dictionary = GameplayAI.choose_actions(state, "zerg", "terran", settings).diagnostics
	if search.selective_depth.budget_skips == 0 or search.selective_depth.continued != 0 or search.simulations_run > 32:
		tests._fail("A full-width matrix should record skipped lethal threats and stay inside the cap")
		return false
	settings.opponent_max_plans = 4
	state.groups[0].units[0].health = 5
	search = GameplayAI.choose_actions(state, "zerg", "terran", settings).diagnostics
	if search.selective_depth.continued != 0:
		tests._fail("Nonlethal volleys without an objective should stay at one turn")
		return false
	tests._pass("Depth respects quiet positions and exhausted budgets")
	return true
