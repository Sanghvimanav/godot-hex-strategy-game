extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Lead = preload("res://src/simulation/lead_shot.gd")


static func position() -> Dictionary:
	var view := Fixtures._one_hp_zergling_vs_marine_state()
	view.groups[1].units[0] = Fixtures._make_unit(2, "res://src/unit/definitions/marine.tres", Vector2i.ZERO)
	view.groups[1].units.append(Fixtures._make_unit(3, "res://src/unit/definitions/zergling.tres", Vector2i(-1, 1)))
	view.observer_group = "terran"
	view.turn_number = 2
	view.command_hexes = {"terran": [-4, 0], "zerg": [4, 0]}
	return view


static func run_all(tests: Node) -> bool:
	var view := position()
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	settings.cache_cover_fire = true
	settings.cache_formation = true
	for preserve in [false, true]:
		settings.preserve_race = preserve
		settings.erase("race_shot")
		var baseline := GameplayAI.choose_actions(view, "terran", "zerg", settings)
		settings.race_shot = true
		var result := GameplayAI.choose_actions(view, "terran", "zerg", settings)
		if not baseline.valid or not result.valid or baseline.diagnostics.has("race_shot") \
				or not result.diagnostics.get("race_shot", {}).get("eligible", false) \
				or result.diagnostics.has("preserve_race") != preserve \
				or baseline.actions[0].action_key != "attack_short" or result.actions[0].action_key != "move_short" \
				or result.actions[0].end_point != [1, 0] or result.diagnostics.simulations_run > 16:
			tests._fail("only the lead-shot trial should switch from firing to advancing in a long race")
			return false
	settings.erase("cache_cover_fire")
	if GameplayAI.choose_actions(view, "terran", "zerg", settings).valid:
		tests._fail("race_shot requires cached Vanguard")
		return false

	var advance := {"action_key": "move_short", "unit_id": 1, "end_point": [1, 0]}
	var shot := {"action_key": "attack_short", "unit_id": 1, "end_point": [-1, 0]}
	var rival := {"action_key": "move_short", "unit_id": 2, "end_point": [-1, 0]}
	var rows := [{"actions": [advance]}, {"actions": [shot]}]
	var replies := [{"actions": [rival]}]
	var race := Lead.shot_race(view, "terran", rows, replies)
	var leaf := {"total": 0.0}
	if race.is_empty() or Lead.adjust(view, "terran", [shot], replies, leaf).total != 24.0 \
			or Lead.adjust(view, "terran", [shot], replies, leaf, race).total != 0.0:
		tests._fail("only speculative runner damage should lose its bonus")
		return false
	view.groups[1].units[0].health = 1
	if Lead.adjust(view, "terran", [shot], replies, leaf, race).total != 24.0:
		tests._fail("projected lethal damage retains the bonus")
		return false
	view.groups[1].units[0].health = 4
	var companion := shot.duplicate()
	companion.unit_id = 4
	view.groups[0].units.append(Fixtures._make_unit(4, "res://src/unit/definitions/marine.tres", Vector2i(0, -1)))
	if Lead.adjust(view, "terran", [shot, companion], replies, leaf, race).total != 24.0:
		tests._fail("keep the trailing companion's contribution")
		return false
	view.groups[1].units[0].health = 2
	if Lead.adjust(view, "terran", [shot, companion], replies, leaf, race).total != 48.0:
		tests._fail("keep both contributions to a projected kill")
		return false
	view.groups[1].units[0].health = 4
	view.groups[0].units[1].cell = [0, 0]
	race = Lead.shot_race(view, "terran", rows, replies)
	if race.is_empty() or Lead.adjust(view, "terran", [advance, companion], replies, leaf, race).total != 24.0:
		tests._fail("one tied leader advancing protects the other shot")
		return false
	if not Lead.shot_race(view, "terran", [rows[1]], replies).is_empty():
		tests._fail("require a retained advance")
		return false
	rival.end_point = [-4, 0]
	if not Lead.shot_race(view, "terran", rows, replies).is_empty():
		tests._fail("preserve urgent defense against a modeled entry")
		return false
	rival.end_point = [-1, 0]
	for cell in [[-4, 0], [-2, 0]]:
		view.groups[1].units[0].cell = cell
		if not Lead.shot_race(view, "terran", rows, replies).is_empty():
			tests._fail("preserve defense against an occupied home or closer rival")
			return false
	view = position()
	view.last_seen = {5: {"turn": 1, "unit": {"unit_id": 5, "cell": [0, 0], "health": 2}}}
	if not Lead.shot_race(view, "terran", rows, replies).is_empty():
		tests._fail("a potentially closer unseen rival makes the race uncertain")
		return false
	view.groups[1].units.clear()
	view.last_seen[5].unit.cell = [1, 0]
	if not Lead.shot_race(view, "terran", rows, []).is_empty():
		tests._fail("memory alone cannot establish an equal race")
		return false
	tests._pass("lead-shot credit respects a retained equal race")
	return true
