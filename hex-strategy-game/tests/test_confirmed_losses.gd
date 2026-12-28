extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	var profile := ArenaPlaytestScenario.SENTINEL
	var settings := ArenaPlaytestScenario.search_settings(profile, "handwritten")
	var expected := ArenaPlaytestScenario.search_settings(ArenaPlaytestScenario.COORDINATED, "handwritten")
	for key in ["hidden_memory", "hidden_fire", "hidden_home", "confirmed_losses"]:
		expected[key] = true
	if settings != expected or profile not in ArenaPlaytestScenario.available_agent_profiles() \
			or not ArenaPlaytestScenario.search_settings(profile, "neural").is_empty() \
			or ArenaPlaytestScenario.build(9620, "terran", profile).arena_playtest.agent_profile != profile:
		tests._fail("Sentinel must keep Coordinated plus all three observation features and death confirmations")
		return false

	var scout := Fixtures._make_unit(1, "res://src/unit/definitions/scout.tres", Vector2i(1, 0))
	var worker := Fixtures._make_unit(2, "res://src/unit/definitions/excavator.tres", Vector2i(-1, 0))
	var spotter := Fixtures._make_unit(3, "res://src/unit/definitions/zergling.tres", Vector2i.ZERO)
	var other := Fixtures._make_unit(4, "res://src/unit/definitions/hydralisk.tres", Vector2i(0, 4))
	var world := {"hex_radius": 4, "tile_resources": {}, "groups": [
		{"name": "terran", "units": [scout, worker]}, {"name": "zerg", "units": [spotter, other]}]}
	var seat := GameplayAI.new()
	seat.observe(world, "test", 1, "zerg", settings)
	scout.cell = [2, 0]
	seat.observe(world, "test", 2, "zerg", settings)
	scout.cell = [3, 0]
	var view := seat.observe(world, "test", 3, "zerg", settings)
	var decision := {"observation": view, "settings": settings}
	var simulation := {"recording": {"died_ids": [1, 2, 3]}}
	var hidden_survived := {"died_ids": [2, 3]}
	if not view.tracks.has(1) or PureStateSimulator.visible_eliminations(view, hidden_survived) != [2] \
			or PureStateGameRollout.deliver_feedback(seat, decision, simulation) != [2]:
		tests._fail("Only the visible enemy's death is public, even when its spotter also dies")
		return false
	world.groups[0].units = []
	world.groups[1].units = [other]
	var after := seat.observe(world, "test", 4, "zerg", settings)
	if not view.last_seen.has(2) or after.last_seen.has(2) or after.tracks.has(2) \
			or not after.last_seen.has(1) or not after.tracks.has(1):
		tests._fail("Remove the confirmed casualty from both memories and retain an unobserved contact")
		return false
	tests._pass("Sentinel filters death confirmations using the pre-turn view")
	return true
