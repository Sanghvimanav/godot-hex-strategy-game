extends RefCounted

const Combined = preload("res://tools/vanguard_combined.gd")
const Race = preload("res://tests/test_race_shot.gd")
const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	var profile := ArenaPlaytestScenario.COORDINATED
	var expected := ArenaPlaytestScenario.search_settings(ArenaPlaytestScenario.COMBINED, "handwritten")
	for flag in ["defensive_threat", "coordinated_plans", "tactical_trade", "stage_support"]:
		expected[flag] = true
	if profile not in ArenaPlaytestScenario.available_agent_profiles() \
			or ArenaPlaytestScenario.search_settings(profile, "handwritten") != expected \
			or not ArenaPlaytestScenario.search_settings(profile, "neural").is_empty() \
			or ArenaPlaytestScenario.build(9620, "terran", profile).arena_playtest.agent_profile != profile:
		tests._fail("Coordinated must preserve Combined and enable all four tactical options in Arena")
		return false
	var world := Race.position()
	world.groups[1].resources = {"private": 99}
	world.groups[1].units.append(Fixtures._make_unit(99, "res://src/unit/definitions/marine.tres", Vector2i(5, 0)))
	var before := world.duplicate(true)
	var result := Combined.compare(world, "terran", 2)
	if not result.get("valid", false) or before != world or result.arms.keys() != Combined.ARMS:
		tests._fail("Same-position Vanguard diagnosis failed: %s" % result)
		return false
	var arms: Dictionary = result.arms
	var profiles := {"depth": ArenaPlaytestScenario.DEEP, "scoring": ArenaPlaytestScenario.SCORING,
			"both": ArenaPlaytestScenario.COMBINED}
	for key in profiles:
		var settings := ArenaPlaytestScenario.search_settings(profiles[key], "handwritten")
		var live := GameplayAI.new().plan_turn(world, "arena", 2, "terran", "zerg", settings)
		if not live.valid or live.actions != arms[key].actions or live.diagnostics.simulations_run != arms[key].total_simulations or live.diagnostics.has("depth") != (key != "scoring"):
			tests._fail("Arena profile diverged from reference: %s" % key)
			return false
	for arm in arms:
		var row: Dictionary = arms[arm]
		tests._log("%s: %s, %d simulations, %d us" % [arm, row.actions, row.total_simulations, row.elapsed_usec])
		if row.actions.is_empty() or row.changed_from_cached != (row.actions != arms.cached.actions) \
				or row.total_simulations != row.base_simulations + row.depth.get("total_simulations", 0):
			tests._fail("Missing actual orders or work for %s" % arm)
			return false
	if arms.cached.actions[0].action_key != "attack_short" or arms.cached.actions[0].end_point != [-1, 0] \
			or arms.scoring.actions[0].action_key != "move_short" or arms.scoring.actions[0].end_point != [1, 0] \
			or arms.depth.actions != arms.scoring.actions or arms.both.actions != arms.scoring.actions \
			or arms.depth.depth.stop != "complete" or arms.both.depth.stop != "complete" \
			or not arms.depth.depth.changed or arms.both.depth.changed \
			or arms.cached.settings != arms.depth.settings or arms.scoring.settings != arms.both.settings \
			or not arms.both.eligible.race_shot or not arms.scoring.eligible.race_shot:
		tests._fail("Expected a live race-shot intervention on both scoring arms")
		return false
	var direct := GameplayAI.new().plan_turn(Race.position(), "clean", 2, "terran", "zerg", arms.cached.settings)
	if direct.actions != arms.cached.actions or direct.diagnostics.simulations_run != arms.cached.total_simulations:
		tests._fail("Hidden unit or resources affected the cached decision")
		return false
	if not _cutoffs():
		tests._fail("Expected interrupted work replay, rejection of altered orders/work, and exact 5 s boundary")
		return false
	tests._pass("Vanguard four-arm selection, work, cutoff and replay")
	return true


static func _cutoffs() -> bool:
	var world := Fixtures._one_hp_zergling_vs_marine_state()
	var ticks := [0]
	var clock := func() -> int:
		ticks[0] += 1
		return 0 if ticks[0] <= 8 else 5000000
	var row := Combined._decide(world, "zerg", 1, "depth", clock)
	if not row.get("valid", false) or row.deadline_poll != 8 or row.depth.interrupted_simulations <= 0 \
			or row.actions != row.base_actions or not Combined._replays(world, "zerg", 1, "depth", row):
		return false
	var altered := row.duplicate(true)
	altered.actions = []
	if Combined._replays(world, "zerg", 1, "depth", altered):
		return false
	altered = row.duplicate(true)
	altered.depth.interrupted_simulations += 1
	if Combined._replays(world, "zerg", 1, "depth", altered):
		return false
	var times := [0, 5000001]
	var late := Combined._decide(world, "zerg", 1, "cached", func(): return times.pop_front())
	return not late.valid and late.error == "decision_deadline"
