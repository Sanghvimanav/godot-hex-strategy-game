extends RefCounted

const PureStateArenaSuite = preload("res://src/simulation/pure_state_arena_suite.gd")
const PureStateGameRollout = preload("res://src/simulation/pure_state_game_rollout.gd")
const PureStateSelfPlaySuite = preload("res://src/simulation/pure_state_self_play_suite.gd")


static func run_all(tests: Node) -> bool:
	var ok := true
	ok = _test_screen_specialists(tests) and ok
	ok = _test_generated_states_are_seeded_and_reproducible(tests) and ok
	ok = _test_fast_preset_covers_each_family_once(tests) and ok
	ok = _test_official_seed_sets_are_frozen_and_nested(tests) and ok
	ok = _test_generated_jobs_receive_turn_allowance(tests) and ok
	ok = _test_arena_pairs_swap_agent_factions_on_identical_state(tests) and ok
	ok = _test_asymmetric_rollout_records_per_side_search_cost(tests) and ok
	ok = _test_capped_replay(tests) and ok
	return ok


static func _test_generated_states_are_seeded_and_reproducible(tests: Node) -> bool:
	tests._log("test_pure_state_arena: seeded generated states are reproducible")
	var first := PureStateArenaSuite.build_generated_state(424242, "fast")
	var again := PureStateArenaSuite.build_generated_state(424242, "fast")
	var different := PureStateArenaSuite.build_generated_state(424243, "fast")
	if first != again:
		tests._fail("same arena seed must reproduce the exact same generated state")
		return false
	if first == different:
		tests._fail("neighboring arena seeds should not collapse to the exact same state")
		return false
	var metadata: Dictionary = first.get("arena_metadata", {})
	if int(metadata.get("scenario_seed", 0)) != 424242 or str(metadata.get("base_scenario_id", "")).is_empty():
		tests._fail("generated arena state should retain seed/family provenance: %s" % metadata)
		return false
	tests._pass("arena randomness is reproducible and records exact scenario provenance")
	return true


static func _test_fast_preset_covers_each_family_once(tests: Node) -> bool:
	tests._log("test_pure_state_arena: fast preset stratifies tactical families")
	var jobs := PureStateArenaSuite.get_preset("fast", 999999)
	if jobs.size() != PureStateArenaSuite.FAST_PAIR_COUNT * 2:
		tests._fail("fast arena should contain %d mirrored games, got %d" % [PureStateArenaSuite.FAST_PAIR_COUNT * 2, jobs.size()])
		return false
	var pair_families: Dictionary = {}
	for job_variant in jobs:
		if not (job_variant is Dictionary):
			continue
		var job: Dictionary = job_variant
		var pair_id := str(job.get("pair_id", ""))
		if not pair_families.has(pair_id):
			pair_families[pair_id] = str(job.get("base_scenario_id", ""))
	var counts: Dictionary = {}
	for family_variant in pair_families.values():
		var family := str(family_variant)
		counts[family] = int(counts.get(family, 0)) + 1
	for family in PureStateArenaSuite.SCENARIO_FAMILIES:
		if int(counts.get(str(family), 0)) != 1:
			tests._fail("fast arena should contain each tactical family exactly once: %s" % counts)
			return false
	tests._pass("eight-pair fast arena covers all tactical families once while keeping seeded variation")
	return true


static func _test_official_seed_sets_are_frozen_and_nested(tests: Node) -> bool:
	tests._log("test_pure_state_arena: official fast/full seeds are stable")
	if PureStateArenaSuite.FAST_SEEDS.size() != PureStateArenaSuite.FAST_PAIR_COUNT:
		tests._fail("fast seed set size must match fast pair count")
		return false
	if PureStateArenaSuite.FULL_SEEDS.size() != PureStateArenaSuite.FULL_PAIR_COUNT:
		tests._fail("full seed set size must match full pair count")
		return false
	for index in range(PureStateArenaSuite.FAST_SEEDS.size()):
		if int(PureStateArenaSuite.FAST_SEEDS[index]) != int(PureStateArenaSuite.FULL_SEEDS[index]):
			tests._fail("fast seeds must be the first stable block of the full set")
			return false
	var normal := PureStateArenaSuite.get_preset("fast", PureStateArenaSuite.DEFAULT_SEED_BASE)
	var ignored_override := PureStateArenaSuite.get_preset("fast", 999999)
	if normal != ignored_override:
		tests._fail("official fast preset must not change when a legacy seed-base argument changes")
		return false
	tests._pass("official arena seeds are explicit, stable, and fast is nested inside full")
	return true


static func _test_generated_jobs_receive_turn_allowance(tests: Node) -> bool:
	tests._log("test_pure_state_arena: procedural variants receive two extra turns")
	var jobs := PureStateArenaSuite.get_preset("fast")
	for job_variant in jobs:
		if not (job_variant is Dictionary):
			continue
		var job: Dictionary = job_variant
		var family := str(job.get("base_scenario_id", ""))
		var expected := int(PureStateArenaSuite.FAMILY_MAX_TURNS.get(family, 10)) + PureStateArenaSuite.ARENA_TURN_ALLOWANCE
		if int(job.get("max_turns", -1)) != expected:
			tests._fail("arena job %s should use family cap + allowance, expected %d got %d" % [str(job.get("game_id", "")), expected, int(job.get("max_turns", -1))])
			return false
	tests._pass("procedural arena jobs get a fixed two-turn resolution allowance")
	return true


static func _test_arena_pairs_swap_agent_factions_on_identical_state(tests: Node) -> bool:
	tests._log("test_pure_state_arena: every seed gets a side-swapped mirror game")
	var jobs := PureStateArenaSuite.get_preset("smoke", 777)
	if jobs.size() != 4:
		tests._fail("smoke arena should contain two generated pairs / four games, got %d" % jobs.size())
		return false
	for pair_start in [0, 2]:
		var a: Dictionary = jobs[pair_start]
		var b: Dictionary = jobs[pair_start + 1]
		if str(a.get("pair_id", "")) != str(b.get("pair_id", "")):
			tests._fail("mirror games must share one pair id")
			return false
		if a.get("state", {}) != b.get("state", {}):
			tests._fail("mirror games must use the exact same generated starting state")
			return false
		if str(a.get("challenger_group", "")) != "terran" or str(b.get("challenger_group", "")) != "zerg":
			tests._fail("challenger must play both factions inside each pair")
			return false
	tests._pass("paired arena games cancel faction/geometry bias by swapping AI ownership")
	return true


static func _test_asymmetric_rollout_records_per_side_search_cost(tests: Node) -> bool:
	tests._log("test_pure_state_arena: asymmetric rollout exposes per-side compute")
	var state := PureStateSelfPlaySuite.build_state("collapse")
	var before := state.duplicate(true)
	var fast := PureStateArenaSuite.agent_settings("fast")
	var balanced := PureStateArenaSuite.agent_settings("balanced")
	var result := PureStateGameRollout.play_game_with_settings(
		state,
		"terran",
		"zerg",
		fast,
		balanced,
		1,
		false
	)
	if state != before:
		tests._fail("arena rollout must not mutate the generated source state")
		return false
	if not bool(result.get("valid", false)):
		tests._fail("asymmetric one-turn arena rollout should be valid: %s" % result)
		return false
	var metrics: Dictionary = result.get("search_metrics", {})
	var terran: Dictionary = metrics.get("terran", {})
	var zerg: Dictionary = metrics.get("zerg", {})
	if int(terran.get("decisions", 0)) != 1 or int(zerg.get("decisions", 0)) != 1:
		tests._fail("both arena agents should record one decision: %s" % metrics)
		return false
	if int(terran.get("simulations", 0)) <= 0 or int(zerg.get("simulations", 0)) <= 0:
		tests._fail("arena metrics should expose simulated plan pairs for both agents: %s" % metrics)
		return false
	tests._pass("arena rollout compares independent configs and measures their search cost")
	return true


static func _test_screen_specialists(tests: Node) -> bool:
	var marine := {"unit_id": 1, "cell": [0, 0], "health": 4, "energy": 4,
		"def_path": "res://src/unit/definitions/marine.tres"}
	var enemy := {"unit_id": 2, "cell": [2, 0], "health": 3, "energy": 4,
		"def_path": "res://src/unit/definitions/zergling.tres"}
	var state := {"hex_radius": 3, "command_hexes": {"terran": [-3, 0], "zerg": [3, 0]},
		"groups": [{"name": "terran", "units": [marine]}, {"name": "zerg", "units": [enemy]}]}
	var script = load("res://tools/screen_specialist.gd")
	if script == null:
		tests._fail("Missing screening opponent")
		return false
	for policy in ["predictive", "rush", "retreat"]:
		if policy == "retreat":
			enemy.cell = [0, 0]
		var choice: Dictionary = script.new().plan_turn(state, "test", 1, "terran", "zerg", {"specialist": policy})
		var key := "move_short" if policy == "rush" else "attack_short"
		if choice.actions.size() != 1 or choice.actions[0].action_key != key or choice.actions[0].end_point != [1, 0]:
			tests._fail("%s should %s on the open approach, got %s" % [policy, key, choice.actions])
			return false
	tests._pass("Local specialists cover an advance, a rush and a retreat")
	return true


static func _test_capped_replay(tests: Node) -> bool:
	var arena = load("res://tools/ai_arena.gd")
	var state := PureStateArenaSuite.build_generated_state(17539, "validation")
	var result := PureStateGameRollout.play_game(state, "terran", "zerg", 1, 8, 1, 1)
	var turn: Dictionary = result.history[0]
	var orders := [{"terran": turn.terran_actions, "zerg": turn.zerg_actions}]
	var replay := PureStateGameRollout.replay_turns(state, "terran", "zerg", orders)
	if result.status != "turn_limit" or replay.status != "playing" \
			or not arena.replay_matches_result(replay, result, 1) \
			or arena.replay_matches_result(replay, result, 2):
		tests._fail("a nonterminal replay must reach the exact Arena cap")
		return false
	tests._pass("Arena accepts unresolved replay only at the turn cap")
	return true
