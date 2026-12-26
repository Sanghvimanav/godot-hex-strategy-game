extends RefCounted
## End-to-end regression: multiple Marines should spread predictive fire across
## plausible simultaneous Zergling destinations instead of stacking every shot
## on the Zergling's planning-time cell.

const PureStateOpponentResponseSearch = preload("res://src/simulation/pure_state_opponent_response_search.gd")
const PureStatePlans = preload("res://src/simulation/pure_state_plans.gd")
const PureStateSimulator = preload("res://src/simulation/pure_state_simulator.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")


static func run_all(tests: Node) -> bool:
	return _test_distinct_threats(tests) and _test_frozen_proposals(tests) and _test_marines_spread_two_tile_fire_across_likely_zergling_moves(tests)


static func _test_frozen_proposals(tests: Node) -> bool:
	var state := _spread_fire_state()
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	state.hex_radius = 1
	state.groups[0].units.pop_back()
	state.groups[1].units.append(_make_unit(5, "res://src/unit/definitions/zergling.tres", Vector2i(0, 1)))
	var balanced := GameplayAI.choose_actions(state, "zerg", "terran", settings)
	settings.distinct_threats = true
	var revised := GameplayAI.choose_actions(state, "zerg", "terran", settings)
	settings.trace_replacements = true
	var traced := GameplayAI.choose_actions(state, "zerg", "terran", settings)
	var info: Dictionary = traced.diagnostics.get("replacement_trace", {}).get("distinct_threats", {})
	if not info.get("eligible") or not info.replaced or info.slot != 0 or info.worst_for_selected or info.worst_ranks != [2]:
		tests._fail("expected trace of a redundant reply replaced before ranking: %s" % [info])
		return false
	if info.get("added") != revised.diagnostics.ranked_results[2].worst_response_actions or info.get("removed", []).is_empty() or info.added == info.removed:
		tests._fail("expected the added reply to be worst for rank two")
		return false
	traced.diagnostics.erase("replacement_trace")
	for decision in [traced, revised]:
		decision.diagnostics.erase("elapsed_ms")
	if traced.actions != revised.actions or traced.diagnostics != revised.diagnostics:
		tests._fail("tracing changed distinct threats search or selection")
		return false
	if balanced.diagnostics.distinct_threat_replaced or not revised.diagnostics.distinct_threat_replaced:
		tests._fail("experimental GameplayAI should replace one redundant Marine reply")
		return false
	if balanced.diagnostics.counter_condition_cells != revised.diagnostics.counter_condition_cells:
		tests._fail("distinct threats must preserve counter conditioning")
		return false
	var original: Array = balanced.diagnostics.ranked_results.map(func(plan): return plan.actions)
	for plan in revised.diagnostics.ranked_results:
		original.erase(plan.actions)
	if not original.is_empty() or revised.diagnostics.simulations_run > 16:
		tests._fail("distinct threats must preserve Balanced proposals and simulation cap")
		return false
	return true


static func _legal(state: Dictionary, id: int, key: String, target: Array) -> Dictionary:
	for action in PureStateLegalActions.get_legal_actions(state, id):
		if action.action_key == key and action.end_point == target:
			return action
	return {}


static func _test_distinct_threats(tests: Node) -> bool:
	var state := _spread_fire_state()
	var source := [
		{"actions": [_legal(state, 1, "attack_short", [0, 0])], "proposal_score": 5},
		{"actions": [_legal(state, 2, "attack_short", [0, 0])], "proposal_score": 4},
		{"actions": [_legal(state, 1, "move_short", [2, 0])], "proposal_score": 3},
		{"actions": [_legal(state, 2, "move_short", [0, -1])], "proposal_score": 2, "objective_progress": 1},
		{"actions": [_legal(state, 2, "attack_short", [0, -1])], "proposal_score": 1},
	]
	var own := [{"actions": [_legal(state, 4, "fast_move", [0, -1])]}]
	for plan in source + own:
		if plan.actions[0].is_empty():
			tests._fail("expected legal Marine spread fixture orders")
			return false
	var baseline := PureStatePlanIntents.select_opponent_candidates(state, "terran", source, 4)
	var revised := preload("res://src/simulation/distinct_threats.gd").select(state, baseline, source, own)
	var away := [{"actions": [_legal(state, 4, "fast_move", [-1, 0])]}]
	if preload("res://src/simulation/distinct_threats.gd").select(state, baseline, source, away) != baseline:
		tests._fail("a shot outside proposed destinations should leave the original replies intact")
		return false
	var actions := revised.map(func(plan): return plan.actions)
	if baseline.size() != 4 or baseline[1].actions != source[1].actions or actions.size() != 4:
		tests._fail("expected redundant attacks in the original four replies")
		return false
	for i in [0, 2, 3, 4]:
		if source[i].actions not in actions:
			tests._fail("second lane should replace redundant fire while preserving retreat and objective")
			return false
	return true


static func _test_marines_spread_two_tile_fire_across_likely_zergling_moves(tests: Node) -> bool:
	tests._log("test_opponent_response_marine_spread: Marines spread predictive two-tile fire")
	var state := _spread_fire_state()

	# The Zergling's two strongest proposals are aggressive fast-moves onto the
	# two adjacent Marines. These are the simultaneous responses the Marine AI
	# must cover without knowing which one will be chosen.
	var zerg_candidates := PureStatePlans.get_candidate_plans(state, "zerg", 8, 2)
	if zerg_candidates.size() != 2:
		tests._fail("expected exactly two retained Zergling response plans, got %d" % zerg_candidates.size())
		return false
	var response_targets: Array[Vector2i] = []
	for candidate_variant in zerg_candidates:
		if not (candidate_variant is Dictionary):
			continue
		var actions: Array = (candidate_variant as Dictionary).get("actions", [])
		if actions.size() != 1 or not (actions[0] is Dictionary):
			continue
		var action: Dictionary = actions[0]
		if str(action.get("action_key", "")) != "fast_move":
			continue
		response_targets.append(_cell_from_variant(action.get("end_point", [])))
	response_targets.sort_custom(func(a: Vector2i, b: Vector2i): return _cell_key(a) < _cell_key(b))
	var expected_targets: Array[Vector2i] = [Vector2i(1, -1), Vector2i(1, 0)]
	expected_targets.sort_custom(func(a: Vector2i, b: Vector2i): return _cell_key(a) < _cell_key(b))
	if response_targets != expected_targets:
		tests._fail("fixture expects top Zergling responses onto [1,-1] and [1,0], got %s" % response_targets)
		return false

	# M1/M2 begin adjacent to the Zergling at [0,0]. M3 is one ring farther out.
	# A Marine attack damages its primary target plus one direction-relative side
	# hex, so the robust joint plan can use distinct fire lanes plus movement to
	# cover both predicted destinations.
	var result := PureStateOpponentResponseSearch.search(state, "terran", "zerg", 8, 40, 8, 2)
	if not bool(result.get("valid", false)):
		tests._fail("Marine opponent-response search should be valid")
		return false
	_print_results(tests, result, 8)

	var best_actions: Array = result.get("best_actions", [])
	var attack_actions: Array = []
	var primary_targets: Dictionary = {}
	var covered_cells: Dictionary = {}
	var saw_two_tile_attack := false
	for action_variant in best_actions:
		if not (action_variant is Dictionary):
			continue
		var action: Dictionary = action_variant
		if str(action.get("action_key", "")) != "attack_short":
			continue
		attack_actions.append(action)
		var target := _cell_from_variant(action.get("end_point", []))
		primary_targets[_cell_key(target)] = true
		var damage_cells := _marine_damage_cells(state, action)
		if damage_cells.size() >= 2:
			saw_two_tile_attack = true
		for damage_cell in damage_cells:
			covered_cells[_cell_key(damage_cell)] = true

	if attack_actions.size() < 2:
		tests._fail("expected at least two Marines to fire in the robust plan, got %s" % _plan_summary(best_actions))
		return false
	if primary_targets.size() < 2:
		tests._fail("expected spread fire across at least two primary targets, got %s" % _plan_summary(best_actions))
		return false
	if not saw_two_tile_attack:
		tests._fail("Marine attack_short should expose its primary + side-hex damage footprint")
		return false

	# Verify the selected joint Marine plan against every retained Zergling response
	# using the real simulator. This intentionally allows the third Marine's move to
	# contribute to the simultaneous tactic instead of requiring every response tile
	# to appear in a static pre-turn shot footprint.
	for candidate_variant in zerg_candidates:
		var candidate: Dictionary = candidate_variant
		var zerg_actions: Array = candidate.get("actions", [])
		var simulation := PureStateSimulator.simulate_turn(state, {
			"terran": best_actions,
			"zerg": zerg_actions,
		})
		if _living_unit_count(simulation.get("next_state", {}), "zerg") != 0:
			tests._fail("selected spread-fire plan should eliminate the Zergling against response %s; plan=%s" % [
				_plan_summary(zerg_actions),
				_plan_summary(best_actions),
			])
			return false

	var worst_breakdown: Dictionary = result.get("best_worst_evaluation_breakdown", {})
	if float(worst_breakdown.get("terminal", 0.0)) <= 0.0:
		tests._fail("spread-fire plan should be a terminal Terran win under either retained move: %s" % worst_breakdown)
		return false

	tests._log("  predicted Zergling destinations: %s" % str(response_targets))
	tests._log("  selected Marine plan: %s" % _plan_summary(best_actions))
	tests._log("  distinct primary targets=%d; static shot footprint=%s" % [primary_targets.size(), covered_cells.keys()])
	_print_runtime(tests, result)
	tests._pass("opponent modeling makes multiple Marines spread their two-tile fire across plausible Zergling moves")
	return true


static func _spread_fire_state() -> Dictionary:
	var zergling := _make_unit(4, "res://src/unit/definitions/zergling.tres", Vector2i(0, 0))
	zergling["health"] = 1
	return {
		"scenario_id": "test_marine_predictive_spread_fire",
		"hex_radius": 4,
		"groups": [
			{
				"name": "terran",
				"resources": {},
				"units": [
					_make_unit(1, "res://src/unit/definitions/marine.tres", Vector2i(1, 0)),
					_make_unit(2, "res://src/unit/definitions/marine.tres", Vector2i(1, -1)),
					_make_unit(3, "res://src/unit/definitions/marine.tres", Vector2i(2, -2)),
				],
			},
			{"name": "zerg", "resources": {}, "units": [zergling]},
		],
		"tile_resources": {},
	}


static func _marine_damage_cells(state: Dictionary, action: Dictionary) -> Array[Vector2i]:
	var found := TurnExecutionCore.find_unit_by_id(state, int(action.get("unit_id", -1)))
	if found.is_empty():
		return []
	var unit: Dictionary = found.get("unit", {})
	var from_cell := _cell_from_variant(unit.get("cell", []))
	var config: Dictionary = Actions.get_action_config("attack_short")
	var raw_cells: Array = TurnExecutionCore.get_damage_cells_for_config(
		from_cell.x,
		from_cell.y,
		action.get("path", []),
		action.get("end_point", []),
		config
	)
	var out: Array[Vector2i] = []
	for raw_cell in raw_cells:
		var cell := _cell_from_variant(raw_cell)
		if cell not in out:
			out.append(cell)
	var target := _cell_from_variant(action.get("end_point", []))
	var aoe: Dictionary = config.get("area_of_effect", {})
	for raw_aoe_cell in HexGrid.get_aoe_tiles(Vector2(from_cell.x, from_cell.y), Vector2(target.x, target.y), aoe):
		var aoe_cell := _cell_from_variant(raw_aoe_cell)
		if aoe_cell not in out:
			out.append(aoe_cell)
	return out


static func _living_unit_count(state: Dictionary, group_name: String) -> int:
	for group_variant in state.get("groups", []):
		if not (group_variant is Dictionary):
			continue
		var group: Dictionary = group_variant
		if str(group.get("name", "")) != group_name:
			continue
		var count := 0
		for unit_variant in group.get("units", []):
			if unit_variant is Dictionary and int((unit_variant as Dictionary).get("health", 0)) > 0:
				count += 1
		return count
	return 0


static func _make_unit(unit_id: int, def_path: String, cell: Vector2i) -> Dictionary:
	var def_dict := TurnExecutionCore.get_unit_def(def_path)
	var max_health := int(def_dict.get("max_health", 2))
	var max_energy := int(def_dict.get("max_energy", 0))
	var start_energy := int(def_dict.get("start_energy", max_energy))
	return {
		"unit_id": unit_id,
		"def_path": def_path,
		"cell": [cell.x, cell.y],
		"health": max_health,
		"max_health": max_health,
		"energy": start_energy,
		"max_energy": max_energy,
		"effects": [],
		"is_active": true,
	}


static func _print_results(tests: Node, result: Dictionary, limit: int) -> void:
	var ranked: Array = result.get("ranked_results", [])
	tests._log("  Marine robust results:")
	for i in range(mini(limit, ranked.size())):
		var item: Dictionary = ranked[i]
		tests._log("    #%d worst=%.2f avg=%.2f proposal=%.2f %s | worst response: %s" % [
			i + 1,
			float(item.get("worst_case_score", 0.0)),
			float(item.get("average_score", 0.0)),
			float(item.get("proposal_score", 0.0)),
			_plan_summary(item.get("actions", [])),
			_plan_summary(item.get("worst_response_actions", [])),
		])


static func _print_runtime(tests: Node, result: Dictionary) -> void:
	var elapsed_ms := float(result.get("elapsed_ms", 0.0))
	var simulations := int(result.get("simulations_run", 0))
	var sims_per_second := 0.0
	if elapsed_ms > 0.0:
		sims_per_second = float(simulations) * 1000.0 / elapsed_ms
	tests._log("  runtime Marine spread 40x2: %d simulations in %.1f ms (%.1f sims/sec), pruned=%d" % [
		simulations,
		elapsed_ms,
		sims_per_second,
		int(result.get("pruned_candidates", 0)),
	])


static func _plan_summary(actions: Array) -> String:
	var parts: PackedStringArray = []
	for action_variant in actions:
		if not (action_variant is Dictionary):
			continue
		var action: Dictionary = action_variant
		parts.append("U%d %s -> %s" % [
			int(action.get("unit_id", -1)),
			str(action.get("action_key", "")),
			str(action.get("end_point", [])),
		])
	return "; ".join(parts)


static func _cell_from_variant(value: Variant) -> Vector2i:
	if value is Vector2i:
		return value
	if value is Vector2:
		return Vector2i(int(value.x), int(value.y))
	if value is Array and value.size() >= 2:
		return Vector2i(int(value[0]), int(value[1]))
	return Vector2i(999, 999)


static func _cell_key(cell: Vector2i) -> String:
	return "%d,%d" % [cell.x, cell.y]
