extends RefCounted
class_name ArenaPlaytestScenario
## Adapts the canonical pure-state Arena suite into the existing local battle scene.
## The pure-state starting state is preserved verbatim in arena_playtest metadata so
## the interactive controller and training exporter can stay aligned with headless Arena.

const PureStateArenaSuite = preload("res://src/simulation/pure_state_arena_suite.gd")
const PureStateNeuralEvaluator = preload("res://src/simulation/pure_state_neural_evaluator.gd")
const PureStateCommandHexRules = preload("res://src/simulation/pure_state_command_hex_rules.gd")

const DEFAULT_PRESET := "fast"
const CHALLENGER := "tactical_challenger"
const CHALLENGER_PLUS := "tactical_challenger_plus"
const PURSUIT := "tactical_pursuit"
const VANGUARD := "tactical_vanguard"
const DEEP := "vanguard_deep"
const SCORING := "vanguard_scoring"
const COMBINED := "vanguard_combined"
const COORDINATED := "vanguard_coordinated"
const SENTINEL := "vanguard_sentinel"
const VARIANTS := [DEEP, SCORING, COMBINED, COORDINATED, SENTINEL]
const CHALLENGERS := [CHALLENGER, CHALLENGER_PLUS, PURSUIT, VANGUARD, DEEP, SCORING, COMBINED, COORDINATED, SENTINEL]
const DEFAULT_AGENT_PROFILE := "fast"
const AI_VARIANT_HANDWRITTEN := "handwritten"
const AI_VARIANT_NEURAL := "neural"
const LocalOpponent = preload("res://src/battle/ai/local_opponent.gd")
const AI_VARIANT_PREVIEW := "selective_preview"
const AI_VARIANT_LLM := "llm"
const DEFAULT_AI_VARIANT := AI_VARIANT_HANDWRITTEN
const DEFAULT_EVALUATOR := AI_VARIANT_HANDWRITTEN


# Policy revision identifies the frozen search, independent of the scenario,
# executable revision and whether a worker or synchronous caller delivers it.
const POLICY_REVISION := "e3090005f6d838e31d9dbb7f00b474f67f7323a9"
const EXPERT_MS := 5000
const REFINEMENT_MS := 4500
const ROOT_SIMULATIONS := PureStateOpponentResponseSearch.RETAIN_LIMIT


static func policy_identity(profile: String) -> Dictionary:
	if profile not in ["balanced", SENTINEL]:
		return {}
	return {
		"agent_profile": profile, "policy_revision": POLICY_REVISION,
		"root_simulations": ROOT_SIMULATIONS, "deadline_ms": EXPERT_MS,
		"refinement_ms": REFINEMENT_MS if profile == SENTINEL else 0,
	}


static func policy_label(profile: String) -> String:
	var identity := policy_identity(profile)
	return "%s · %s · %d ms" % [profile.capitalize(), identity.policy_revision.left(7), identity.deadline_ms]


static func available_seeds() -> Array[int]:
	var seeds: Array[int] = []
	for raw_seed in PureStateArenaSuite.FAST_SEEDS:
		seeds.append(int(raw_seed))
	return seeds


static func available_agent_profiles() -> Array[String]:
	return ["fast", "balanced", CHALLENGER, CHALLENGER_PLUS, PURSUIT, VANGUARD, DEEP, SCORING, COMBINED, COORDINATED, SENTINEL, "wide", "broad"]


static func search_settings(profile: String, evaluator: String) -> Dictionary:
	if profile not in CHALLENGERS:
		return PureStateArenaSuite.agent_settings(profile, evaluator)
	if evaluator != AI_VARIANT_HANDWRITTEN:
		return {}
	if profile == SENTINEL:
		var sentinel := search_settings(COORDINATED, evaluator)
		sentinel.hidden_memory = true
		sentinel.hidden_fire = true
		sentinel.hidden_home = true
		sentinel.confirmed_losses = true
		return sentinel
	if profile == COORDINATED:
		var coordinated := search_settings(COMBINED, evaluator)
		coordinated.defensive_threat = true
		coordinated.coordinated_plans = true
		coordinated.tactical_trade = true
		coordinated.stage_support = true
		return coordinated
	if profile in VARIANTS:
		var cached := search_settings(VANGUARD, evaluator)
		cached.cache_formation = true
		cached.cache_cover_fire = true
		if profile in [SCORING, COMBINED]:
			cached.preserve_race = true
			cached.race_shot = true
		if profile in [DEEP, COMBINED]:
			cached.vanguard_depth = true
		return cached
	var settings := PureStateArenaSuite.agent_settings("balanced", evaluator)
	settings.forecast_fire = true
	settings.secure_entry = true
	settings.vary_paths = true
	if profile in [CHALLENGER_PLUS, PURSUIT, VANGUARD]:
		settings.lead_shot = true
		settings.spread_out = true
	if profile == CHALLENGER_PLUS:
		settings.fog_guard = true
	elif profile in [PURSUIT, VANGUARD]:
		settings.measured_guard = true
		settings.fast_intercept = true
	if profile == VANGUARD:
		settings.safe_exit = true
		settings.supported_hold = true
		settings.cover_fire = true
	return settings


static func available_ai_variants() -> Array[String]:
	return [AI_VARIANT_HANDWRITTEN, AI_VARIANT_NEURAL, AI_VARIANT_LLM, AI_VARIANT_PREVIEW]


static func build(
	scenario_seed: int,
	human_group: String = "terran",
	agent_profile: String = DEFAULT_AGENT_PROFILE,
	map_profile: String = PureStateArenaSuite.DEFAULT_MAP_PROFILE,
	preset: String = DEFAULT_PRESET,
	ai_variant: String = DEFAULT_AI_VARIANT,
	neural_checkpoint_path: String = PureStateNeuralEvaluator.DEFAULT_CHECKPOINT_PATH,
	budget_ms: int = 500
) -> Dictionary:
	if human_group not in ["terran", "zerg"]:
		return {}
	if agent_profile not in available_agent_profiles():
		return {}
	if agent_profile in CHALLENGERS and ai_variant != AI_VARIANT_HANDWRITTEN:
		return {}
	if map_profile not in PureStateArenaSuite.available_map_profiles():
		return {}
	if ai_variant not in available_ai_variants():
		return {}
	if ai_variant == AI_VARIANT_NEURAL and neural_checkpoint_path.strip_edges().is_empty():
		return {}

	var pure_state := PureStateArenaSuite.build_generated_state(scenario_seed, preset, map_profile)
	if pure_state.is_empty():
		return {}
	var arena_metadata: Dictionary = (pure_state.get("arena_metadata", {}) as Dictionary).duplicate(true)
	var family := str(arena_metadata.get("base_scenario_id", "arena"))
	var max_turns := int(PureStateArenaSuite.FAMILY_MAX_TURNS.get(family, 10)) + PureStateArenaSuite.ARENA_TURN_ALLOWANCE
	return _adapt(pure_state, scenario_seed, human_group, agent_profile, map_profile, preset,
		ai_variant, neural_checkpoint_path, budget_ms, arena_metadata, family, max_turns)


const Tactical = preload("res://tools/tactical_six.gd")
const Proposal = preload("res://src/battle/ai/proposal_model.gd")


static func tactical(number: int, human_group: String, checkpoint: Dictionary) -> Dictionary:
	if number < 1 or number > Tactical.FAMILIES.size() or human_group not in ["terran", "zerg"]:
		return {}
	if not checkpoint.is_empty():
		checkpoint = Proposal.resolve_checkpoint(checkpoint)
		if checkpoint.is_empty():
			return {}
	var state := Tactical.opening(number)
	if state.is_empty():
		return {}
	var scenario := _adapt(state, number, human_group, SENTINEL, Tactical.IDENTITY.map_profile,
		"public", AI_VARIANT_HANDWRITTEN, "", EXPERT_MS, Tactical.IDENTITY, Tactical.FAMILIES[number - 1], 60)
	var config: Dictionary = scenario.arena_playtest
	config.suite_version = Tactical.IDENTITY.arena_suite_version
	config.budget_ms = EXPERT_MS
	config.proposal_checkpoint = checkpoint.duplicate()
	scenario.id += "_tactical"
	return scenario


static func _adapt(pure_state: Dictionary, scenario_seed: int, human_group: String,
		agent_profile: String, map_profile: String, preset: String, ai_variant: String,
		neural_checkpoint_path: String, budget_ms: int, arena_metadata: Dictionary,
		family: String, max_turns: int) -> Dictionary:
	var live_groups: Array = []
	for group_variant in pure_state.get("groups", []):
		if not (group_variant is Dictionary):
			continue
		var pure_group: Dictionary = group_variant
		var group_name := str(pure_group.get("name", ""))
		var live_group := {
			"name": group_name,
			"ai": group_name != human_group,
			"resources": (pure_group.get("resources", {}) as Dictionary).duplicate(true),
			"units": [],
		}
		for unit_variant in pure_group.get("units", []):
			if not (unit_variant is Dictionary):
				continue
			var unit_spec: Dictionary = (unit_variant as Dictionary).duplicate(true)
			unit_spec["cell"] = _cell_to_vector2i(unit_spec.get("cell", [0, 0]))
			live_group.units.append(unit_spec)
		live_groups.append(live_group)

	# Compute the same objective coordinates the live/headless controllers will use,
	# but do it on a duplicate so initial_state remains the verbatim generated Arena
	# state. Including the coordinates in the scenario description also gives the
	# existing LLM snapshot an explicit target instead of only the abstract rule.
	var ai_group := "zerg" if human_group == "terran" else "terran"
	var objective_state: Dictionary = pure_state.duplicate(true)
	var command_hexes := PureStateCommandHexRules.ensure_command_hexes(objective_state, human_group, ai_group)
	var command_hex_text := "Terran command hex: %s. Zerg command hex: %s." % [
		str(command_hexes.get("terran", [])),
		str(command_hexes.get("zerg", [])),
	]

	var evaluator := ai_variant
	if ai_variant == AI_VARIANT_PREVIEW:
		if budget_ms not in LocalOpponent.BUDGETS:
			return {}
		evaluator = AI_VARIANT_HANDWRITTEN
		agent_profile = "balanced"
	var scenario_id := "arena_playtest_s%d_%s_%s" % [scenario_seed, ai_variant, agent_profile]
	var variant_description := "canonical GameplayAI with the handwritten evaluator (%s profile)" % agent_profile
	if ai_variant == AI_VARIANT_PREVIEW:
		variant_description = "%s · %d ms" % [LocalOpponent.PREVIEW_LABEL, budget_ms]
	elif ai_variant == AI_VARIANT_NEURAL:
		variant_description = "canonical GameplayAI with the neural evaluator (%s profile)" % agent_profile
	elif ai_variant == AI_VARIANT_LLM:
		variant_description = "the existing single-player LLM planner"
	return {
		"id": scenario_id,
		"display_name": "Arena: %s — seed %d" % [_pretty_family(family), scenario_seed],
		"category": "arena",
		"description": (
			"Human vs %s. "
			+ "Win by elimination or by occupying the enemy command hex through one complete turn. %s "
			+ "The same living unit must remain on the enemy command hex from the start through the end of a complete resolved turn. "
			+ "The AI chooses from the same hidden pre-turn state as you. %s"
		) % [variant_description, command_hex_text,
			"Private diagnostic only." if agent_profile == SENTINEL else "Playtest traces and training-ready examples are saved locally."],
		"hex_radius": int(pure_state.get("hex_radius", 5)),
		"groups": live_groups,
		"tile_resources": (pure_state.get("tile_resources", {}) as Dictionary).duplicate(true),
		"arena_playtest": {
			"enabled": true,
			"preset": preset,
			"suite_version": PureStateArenaSuite.SUITE_VERSION,
			"scenario_seed": scenario_seed,
			"base_scenario_id": family,
			"map_profile": map_profile,
			"ai_variant": ai_variant,
			"agent_profile": agent_profile,
			"budget_ms": budget_ms if ai_variant == AI_VARIANT_PREVIEW else 0,
			"search_profile_applies": ai_variant != AI_VARIANT_LLM,
			"evaluator": evaluator,
			"neural_checkpoint_path": neural_checkpoint_path if ai_variant == AI_VARIANT_NEURAL else "",
			"command_hexes_preview": command_hexes.duplicate(true),
			"max_turns": max_turns,
			"arena_metadata": arena_metadata,
			"initial_state": pure_state.duplicate(true),
		},
	}


static func _cell_to_vector2i(value: Variant) -> Vector2i:
	if value is Vector2i:
		return value
	if value is Vector2:
		return Vector2i(int(value.x), int(value.y))
	if value is Array and value.size() >= 2:
		return Vector2i(int(value[0]), int(value[1]))
	return Vector2i.ZERO


static func _pretty_family(value: String) -> String:
	return value.replace("_", " ").capitalize()
