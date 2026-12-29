extends RefCounted

const ArenaPlaytestScenario = preload("res://src/battle/arena_playtest_scenario.gd")
const ArenaPlaytestData = preload("res://src/battle/arena_playtest_data.gd")
const PureStateArenaSuite = preload("res://src/simulation/pure_state_arena_suite.gd")
const PureStateSelfPlaySuite = preload("res://src/simulation/pure_state_self_play_suite.gd")


static func run_all(tests: Node) -> bool:
	var ok := _test_committed_losses(tests)
	ok = _test_playtest_scripts_load(tests) and ok
	ok = _test_playable_scenario_preserves_arena_state_and_ids(tests) and ok
	ok = _test_ai_variants_preserve_routing_config(tests) and ok
	ok = _test_terminal_human_game_emits_policy_and_value_examples(tests) and ok
	ok = _test_turn_limit_keeps_policy_data_without_value_labels(tests) and ok
	return ok


static func _test_playtest_scripts_load(tests: Node) -> bool:
	tests._log("test_arena_playtest: integration scripts and picker scene load")
	var controller := load("res://src/battle/arena_playtest_controller.gd") as GDScript
	var picker := load("res://src/battle/arena_playtest_picker.gd") as GDScript
	var arena_units := load("res://src/battle/nodes/units/arena_units_container.gd") as GDScript
	var picker_scene := load("res://src/battle/arena_playtest_picker.tscn") as PackedScene
	if controller == null or picker == null or arena_units == null or picker_scene == null:
		tests._fail("Arena playtest integration scripts/scenes should all parse and load")
		return false
	tests._pass("Arena controller, picker, UnitsContainer layer, and picker scene all load")
	return true


static func _test_playable_scenario_preserves_arena_state_and_ids(tests: Node) -> bool:
	tests._log("test_arena_playtest: playable adapter preserves canonical Arena provenance")
	var seed := int(PureStateArenaSuite.FAST_SEEDS[0])
	var expected_state := PureStateArenaSuite.build_generated_state(seed, "fast", PureStateArenaSuite.DEFAULT_MAP_PROFILE)
	var scenario := ArenaPlaytestScenario.build(seed, "zerg", "balanced")
	if scenario.is_empty():
		tests._fail("playable Arena scenario should build from an official seed")
		return false
	var config: Dictionary = scenario.get("arena_playtest", {})
	if config.get("initial_state", {}) != expected_state:
		tests._fail("playable adapter must retain the exact pure-state Arena start")
		return false
	if str(config.get("agent_profile", "")) != "balanced" or str(config.get("evaluator", "")) != "handwritten" or str(config.get("ai_variant", "")) != "handwritten":
		tests._fail("playable adapter should preserve selected handwritten agent config: %s" % config)
		return false
	var found_human := false
	var found_ai := false
	for group_variant in scenario.get("groups", []):
		if not (group_variant is Dictionary):
			continue
		var group: Dictionary = group_variant
		var group_name := str(group.get("name", ""))
		if group_name == "zerg" and not bool(group.get("ai", true)):
			found_human = true
		if group_name == "terran" and bool(group.get("ai", false)):
			found_ai = true
		for unit_variant in group.get("units", []):
			if not (unit_variant is Dictionary):
				continue
			var unit: Dictionary = unit_variant
			if not unit.has("unit_id") or not (unit.get("cell") is Vector2i):
				tests._fail("live Arena units must keep stable unit_id and convert cells for the scene: %s" % unit)
				return false
	if not found_human or not found_ai:
		tests._fail("requested human faction should be human and opponent should be AI")
		return false
	var container := preload("res://src/battle/nodes/units/arena_units_container.gd").new()
	tests.add_child(container)
	container.apply_scenario(scenario)
	var opening := container.opening.state()
	container.free()
	expected_state["command_hexes"] = config.command_hexes_preview
	if opening != expected_state:
		tests._fail("Visual Arena must start from the generated headless deployment and objectives")
		return false
	tests._pass("Arena seed, search config, faction ownership, and stable unit IDs survive the live adapter")
	return true


static func _test_ai_variants_preserve_routing_config(tests: Node) -> bool:
	tests._log("test_arena_playtest: handwritten, neural, and LLM variants stay explicit")
	var seed := int(PureStateArenaSuite.FAST_SEEDS[0])
	var profile := ArenaPlaytestScenario.CHALLENGER
	var trial := ArenaPlaytestScenario.search_settings(profile, "handwritten")
	var expected := PureStateArenaSuite.agent_settings("balanced")
	expected.merge({"forecast_fire": true, "secure_entry": true, "vary_paths": true}, true)
	if trial != expected or ArenaPlaytestScenario.search_settings("balanced", "handwritten").has("forecast_fire"):
		tests._fail("Tactical Challenger must preserve Balanced and enable all three options")
		return false
	for side in ["terran", "zerg"]:
		var match_config := ArenaPlaytestScenario.build(seed, side, profile)
		if match_config.is_empty() or match_config.arena_playtest.agent_profile != profile:
			tests._fail("Arena must record the Challenger profile for either seat")
			return false
	if not ArenaPlaytestScenario.search_settings(profile, "neural").is_empty():
		tests._fail("Challenger requires handwritten search")
		return false
	var plus := ArenaPlaytestScenario.CHALLENGER_PLUS
	expected.merge({"fog_guard": true, "lead_shot": true, "spread_out": true}, true)
	if plus not in ArenaPlaytestScenario.available_agent_profiles() or ArenaPlaytestScenario.search_settings(plus, "handwritten") != expected:
		tests._fail("Tactical Challenger Plus must add all three options to Tactical Challenger")
		return false
	for variant in ["neural", "llm", "selective_preview"]:
		if not ArenaPlaytestScenario.build(seed, "terran", plus, PureStateArenaSuite.DEFAULT_MAP_PROFILE, "fast", variant).is_empty():
			tests._fail("Plus requires handwritten search")
			return false
	var config := ArenaPlaytestScenario.build(9620, "terran", plus)
	if config.is_empty() or config.arena_playtest.agent_profile != plus:
		tests._fail("Worker Screen must preserve the Plus profile")
		return false
	var plan := GameplayAI.new().plan_turn(config.arena_playtest.initial_state, "plus", 1, "zerg", "terran", expected)
	if not plan.valid or plan.observation.get("turn_number") != 1 or plan.diagnostics.simulations_run > 16 or plan.diagnostics.tactical_trial.trials.size() != 3:
		tests._fail("Plus must plan with sighting history and all three trials within budget")
		return false
	var pursuit := ArenaPlaytestScenario.PURSUIT
	expected.erase("fog_guard")
	expected.measured_guard = true
	expected.fast_intercept = true
	var settings := ArenaPlaytestScenario.search_settings(pursuit, "handwritten")
	if pursuit not in ArenaPlaytestScenario.available_agent_profiles() or settings != expected:
		tests._fail("Tactical Pursuit must use the combined Plus replay settings")
		return false
	for variant in ["neural", "llm", "selective_preview"]:
		if not ArenaPlaytestScenario.build(seed, "terran", pursuit, PureStateArenaSuite.DEFAULT_MAP_PROFILE, "fast", variant).is_empty():
			tests._fail("Pursuit requires handwritten search")
			return false
	config = ArenaPlaytestScenario.build(9620, "terran", pursuit)
	if config.is_empty() or config.arena_playtest.agent_profile != pursuit:
		tests._fail("Worker Screen must record Tactical Pursuit separately")
		return false
	plan = GameplayAI.new().plan_turn(config.arena_playtest.initial_state, "pursuit", 1, "zerg", "terran", settings)
	if not plan.valid or plan.observation.get("turn_number") != 1 or plan.diagnostics.simulations_run > 16 or not plan.diagnostics.tactical_trial.trials.has("fast_intercept") or not plan.diagnostics.tactical_trial.trials.has("measured_guard"):
		tests._fail("Pursuit must use both changes with sighting history within budget")
		return false
	var vanguard := ArenaPlaytestScenario.VANGUARD
	var additions := ["safe_exit", "supported_hold", "cover_fire"]
	for option in additions:
		expected[option] = true
	settings = ArenaPlaytestScenario.search_settings(vanguard, "handwritten")
	if vanguard not in ArenaPlaytestScenario.available_agent_profiles() or settings != expected:
		tests._fail("Vanguard must add all three experiments to Pursuit")
		return false
	for variant in ["neural", "llm", "selective_preview"]:
		if not ArenaPlaytestScenario.build(seed, "terran", vanguard, PureStateArenaSuite.DEFAULT_MAP_PROFILE, "fast", variant).is_empty():
			tests._fail("Vanguard requires handwritten search")
			return false
	for side in ["terran", "zerg"]:
		config = ArenaPlaytestScenario.build(9620, side, vanguard)
		if config.is_empty() or config.arena_playtest.agent_profile != vanguard:
			tests._fail("Arena must record Vanguard separately for both seats")
			return false
		var opponent := "zerg" if side == "terran" else "terran"
		plan = GameplayAI.new().plan_turn(config.arena_playtest.initial_state, "vanguard", 1, opponent, side, settings)
		if not plan.valid or plan.diagnostics.simulations_run > 16 or not additions.all(func(key): return key in plan.diagnostics.tactical_trial.trials):
			tests._fail("Vanguard must activate all three changes within budget")
			return false
	for human in ["terran", "zerg"]:
		var ai := "zerg" if human == "terran" else "terran"
		var scenario := ArenaPlaytestScenario.build(9620, human, "vanguard_sentinel")
		var trace: Dictionary = ArenaPlaytestData.build_artifacts("synthetic", human, ai, scenario.arena_playtest,
				[], {}, "turn_limit", "", "turn_limit").trace
		var pin: Dictionary = trace.source.get("policy_identity", {})
		if pin.get("agent_profile") != "vanguard_sentinel" or pin.get("policy_revision") != "e3090005f6d838e31d9dbb7f00b474f67f7323a9" \
				or trace.source.get("delivery") != "arena_synchronous" or trace.source.ai_group != ai \
				or scenario.arena_playtest.budget_ms != 0 or pin.get("refinement_ms") != 4500:
			tests._fail("Arena must preserve frozen identity separately from synchronous delivery")
			return false
	var fake_checkpoint := "res://models/test_candidate.pt"
	var neural := ArenaPlaytestScenario.build(
		seed,
		"terran",
		"wide",
		PureStateArenaSuite.DEFAULT_MAP_PROFILE,
		"fast",
		ArenaPlaytestScenario.AI_VARIANT_NEURAL,
		fake_checkpoint
	)
	var llm := ArenaPlaytestScenario.build(
		seed,
		"terran",
		"broad",
		PureStateArenaSuite.DEFAULT_MAP_PROFILE,
		"fast",
		ArenaPlaytestScenario.AI_VARIANT_LLM
	)
	var neural_config: Dictionary = neural.get("arena_playtest", {})
	var llm_config: Dictionary = llm.get("arena_playtest", {})
	if str(neural_config.get("ai_variant", "")) != "neural" or str(neural_config.get("evaluator", "")) != "neural":
		tests._fail("neural variant should route to the neural GameplayAI evaluator: %s" % neural_config)
		return false
	if str(neural_config.get("neural_checkpoint_path", "")) != fake_checkpoint or not bool(neural_config.get("search_profile_applies", false)):
		tests._fail("neural variant should preserve checkpoint and search profile: %s" % neural_config)
		return false
	if str(llm_config.get("ai_variant", "")) != "llm" or str(llm_config.get("evaluator", "")) != "llm":
		tests._fail("LLM variant should stay distinct from GameplayAI evaluators: %s" % llm_config)
		return false
	if bool(llm_config.get("search_profile_applies", true)):
		tests._fail("LLM variant should not claim the GameplayAI search profile applies: %s" % llm_config)
		return false
	tests._pass("Arena variant metadata cleanly distinguishes handwritten, neural, and existing LLM routing")
	return true


static func _test_terminal_human_game_emits_policy_and_value_examples(tests: Node) -> bool:
	tests._log("test_arena_playtest: terminal human games become policy + value data")
	var before := PureStateSelfPlaySuite.build_state("collapse")
	var after := before.duplicate(true)
	for group_variant in after.get("groups", []):
		if group_variant is Dictionary and str((group_variant as Dictionary).get("name", "")) == "zerg":
			for unit_variant in (group_variant as Dictionary).get("units", []):
				if unit_variant is Dictionary:
					(unit_variant as Dictionary)["health"] = 0
	var human_action := {
		"unit_id": 1,
		"action_key": "test_action",
		"path": [],
		"end_point": [0, 0],
	}
	var history := [{
		"turn": 1,
		"state_before": before.duplicate(true),
		"state_after": after.duplicate(true),
		"human_actions": [human_action],
		"ai_actions": [],
	}]
	var config := _config()
	var artifacts := ArenaPlaytestData.build_artifacts(
		"human-terminal-test",
		"terran",
		"zerg",
		config,
		history,
		after,
		"terminal",
		"terran",
		"elimination"
	)
	var policy: Array = artifacts.get("human_policy_examples", [])
	var values: Array = artifacts.get("value_examples", [])
	if policy.size() != 1:
		tests._fail("one completed human turn should emit one policy example, got %d" % policy.size())
		return false
	if values.size() != 4:
		tests._fail("one-turn terminal rollout should emit pre/final value states for both perspectives, got %d" % values.size())
		return false
	var policy_example: Dictionary = policy[0]
	if policy_example.get("chosen_actions", []) != [human_action] or float(policy_example.get("terminal_outcome", 0.0)) != 1.0:
		tests._fail("policy example should retain the human choice and terminal result: %s" % policy_example)
		return false
	if str(policy_example.get("opponent_variant", "")) != "handwritten":
		tests._fail("policy example should preserve which opponent generated the response: %s" % policy_example)
		return false
	config.agent_profile = "vanguard_sentinel"
	var diagnostic := ArenaPlaytestData.build_artifacts("sentinel", "terran", "zerg", config, history,
			after, "terminal", "terran", "elimination")
	if not diagnostic.human_policy_examples.is_empty() or not diagnostic.value_examples.is_empty() \
			or diagnostic.trace.source.get("evaluation_allowed") != false or diagnostic.trace.turns != history:
		tests._fail("Sentinel diagnostics must stay private and outside training and evaluation")
		return false
	tests._pass("terminal playtests reuse the value schema and preserve human choices plus opponent variant")
	return true


static func _test_turn_limit_keeps_policy_data_without_value_labels(tests: Node) -> bool:
	tests._log("test_arena_playtest: unresolved games do not poison value targets")
	var state := PureStateSelfPlaySuite.build_state("collapse")
	var history := [{
		"turn": 1,
		"state_before": state.duplicate(true),
		"state_after": state.duplicate(true),
		"human_actions": [],
		"ai_actions": [],
	}]
	var artifacts := ArenaPlaytestData.build_artifacts(
		"human-turn-limit-test",
		"terran",
		"zerg",
		_config(),
		history,
		state,
		"turn_limit",
		"",
		"turn_limit"
	)
	if (artifacts.get("human_policy_examples", []) as Array).size() != 1:
		tests._fail("turn-limit game should still retain the observed human policy choice")
		return false
	if not (artifacts.get("value_examples", []) as Array).is_empty():
		tests._fail("unresolved turn-limit game must not create speculative value labels")
		return false
	var policy_example: Dictionary = (artifacts.get("human_policy_examples", []) as Array)[0]
	if policy_example.get("terminal_outcome", "sentinel") != null:
		tests._fail("unresolved policy examples should carry a null terminal outcome")
		return false
	tests._pass("unresolved matches remain useful demonstrations without inventing a winner")
	return true


static func _config() -> Dictionary:
	return {
		"suite_version": PureStateArenaSuite.SUITE_VERSION,
		"preset": "fast",
		"scenario_seed": int(PureStateArenaSuite.FAST_SEEDS[0]),
		"base_scenario_id": "mixed_force",
		"map_profile": PureStateArenaSuite.DEFAULT_MAP_PROFILE,
		"ai_variant": "handwritten",
		"agent_profile": "fast",
		"evaluator": "handwritten",
		"arena_metadata": {},
	}


static func _test_committed_losses(tests: Node) -> bool:
	var controller := ArenaPlaytestController.new()
	controller._ai_group = "zerg"
	controller._human_group = "terran"
	controller._planned_turn_number = 1
	var view := {"observer_group": "zerg", "groups": [
		{"name": "terran", "units": [{"unit_id": 1}]}, {"name": "zerg", "units": []}]}
	controller._pending_ai_decision = {"observation": view, "settings": {"confirmed_losses": true}}
	var result := TurnResult.new()
	result.resolved_turn = 1
	result.orders = {"terran": [], "zerg": []}
	result.capture = {"occupants": {}, "completed": {}}
	var phase := result.begin_phase("attack")
	phase.unit_changes = {1: {"removed": true}, 2: {"removed": true}, 3: {"removed": false}}
	controller._on_turn_committed(result)
	controller._on_turn_committed(result)
	var ok: bool = controller._history.size() == 1 and controller._history[0].execution.died_ids == [1, 2] \
			and controller._history[0].ai_observation.confirmed == [1]
	controller.free()
	if not ok:
		tests._fail("Record committed losses once and confirm only visible enemy eliminations")
	return ok
