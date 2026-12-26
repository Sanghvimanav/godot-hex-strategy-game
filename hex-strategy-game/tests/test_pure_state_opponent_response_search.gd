extends RefCounted
## End-to-end tests for bounded simultaneous opponent-response search.

const PureStateOpponentResponseSearch = preload("res://src/simulation/pure_state_opponent_response_search.gd")
const PureStateOneTurnSearch = preload("res://src/simulation/pure_state_one_turn_search.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")


static func run_all(tests: Node) -> bool:
	var ok := _test_joint_focus(tests)
	ok = _test_joint_trace(tests) and ok
	ok = _test_unchanged_orders(tests) and ok
	ok = _test_split(tests) and ok
	ok = _test_escape(tests) and ok
	ok = _test_search_is_bounded_deterministic_and_pure(tests) and ok
	ok = _test_response_search_avoids_predictable_shot(tests) and ok
	ok = _test_collapse_stays_winning_under_responses(tests) and ok
	return ok


static func _test_search_is_bounded_deterministic_and_pure(tests: Node) -> bool:
	tests._log("test_pure_state_opponent_response_search: bounded deterministic pure")
	var state := _one_hp_zergling_vs_marine_state()
	var before := state.duplicate(true)
	var first := PureStateOpponentResponseSearch.search(state, "zerg", "terran", 8, 4, 13, 4)
	var second := PureStateOpponentResponseSearch.search(state, "zerg", "terran", 8, 4, 13, 4)
	if not bool(first.get("valid", false)):
		tests._fail("expected valid opponent-response search")
		return false
	if state != before:
		tests._fail("opponent-response search must not mutate source state")
		return false
	if int(first.get("own_candidates_considered", 0)) > 4 or int(first.get("opponent_candidates_considered", 0)) > 4:
		tests._fail("search should respect own/opponent plan bounds")
		return false
	if int(first.get("simulations_run", 0)) > 16:
		tests._fail("4 x 4 bounds should require at most 16 simulations")
		return false
	if first.get("best_actions", []) != second.get("best_actions", []):
		tests._fail("identical inputs should choose identical robust actions")
		return false
	if not is_equal_approx(float(first.get("best_worst_case_score", 0.0)), float(second.get("best_worst_case_score", 0.0))):
		tests._fail("identical inputs should produce identical worst-case value")
		return false
	_print_runtime(tests, "bounded 4x4", first)
	tests._pass("opponent-response search is bounded, deterministic, and pure")
	return true


static func _test_response_search_avoids_predictable_shot(tests: Node) -> bool:
	tests._log("test_pure_state_opponent_response_search: potential opponent shots change move")
	var state := _one_hp_zergling_vs_marine_state()

	# With no opponent action supplied, one-turn search sees every surviving move as
	# materially equivalent and uses proposal score to move closer to the Marine.
	var one_turn := PureStateOneTurnSearch.search(state, "zerg", {}, 8, 8)
	if not bool(one_turn.get("valid", false)):
		tests._fail("comparison one-turn search should be valid")
		return false
	var one_turn_target := _single_target(one_turn.get("best_actions", []))
	var exposed_targets := [Vector2i(-1, 0), Vector2i(-1, 1)]
	if one_turn_target not in exposed_targets:
		tests._fail("test setup expects no-response search to choose a closer exposed hex, got %s" % one_turn_target)
		return false

	# Give the Marine all of its local actions so attacks on empty-at-planning-time
	# adjacent hexes are represented among plausible simultaneous responses.
	var robust := PureStateOpponentResponseSearch.search(state, "zerg", "terran", 8, 8, 13, 13)
	if not bool(robust.get("valid", false)):
		tests._fail("robust search should be valid")
		return false
	_print_top_results(tests, robust, 6)
	_print_runtime(tests, "1v1 8x13", robust)
	var robust_target := _single_target(robust.get("best_actions", []))
	if robust_target in exposed_targets:
		tests._fail("opponent-response search should avoid a hex the adjacent Marine can pre-target; got %s" % robust_target)
		return false
	var breakdown: Dictionary = robust.get("best_worst_evaluation_breakdown", {})
	if int(breakdown.get("friendly_units", 0)) != 1:
		tests._fail("robust choice should keep the 1-HP Zergling alive under its worst generated response: %s" % breakdown)
		return false
	if int(robust.get("opponent_candidates_considered", 0)) < 10:
		tests._fail("test should retain a broad Marine response set")
		return false
	tests._log("  no-response search chose %s; opponent-response search chose %s" % [one_turn_target, robust_target])
	tests._log("  worst generated Marine response: %s" % _plan_summary(robust.get("best_worst_response_actions", [])))
	tests._pass("potential opponent attacks change the selected move toward robust survival")
	return true


static func _test_collapse_stays_winning_under_responses(tests: Node) -> bool:
	tests._log("test_pure_state_opponent_response_search: collapse remains robust win")
	var state := _pure_state_from_scenario("eval_phase_4zerglings_collapse_3marines")
	var result := PureStateOpponentResponseSearch.search(state, "zerg", "terran", 8, 12, 5, 4)
	if not bool(result.get("valid", false)):
		tests._fail("collapse opponent-response search should be valid")
		return false
	_print_top_results(tests, result, 5)
	_print_runtime(tests, "collapse 12x4", result)
	var best_actions: Array = result.get("best_actions", [])
	if best_actions.size() != 4:
		tests._fail("collapse robust plan should contain four Zergling actions")
		return false
	for action_variant in best_actions:
		if not (action_variant is Dictionary):
			tests._fail("collapse action should be dictionary")
			return false
		var action: Dictionary = action_variant
		if str(action.get("action_key", "")) != "fast_move" or _cell_from_variant(action.get("end_point", [])) != Vector2i(-2, 1):
			tests._fail("expected all four Zerglings to collapse onto [-2,1], got %s" % best_actions)
			return false
	var breakdown: Dictionary = result.get("best_worst_evaluation_breakdown", {})
	if float(breakdown.get("terminal", 0.0)) <= 0.0:
		tests._fail("collapse should remain a terminal Zerg win even against worst generated Marine response: %s" % breakdown)
		return false
	tests._pass("opponent-response search keeps the immediate winning collapse")
	return true


static func _print_top_results(tests: Node, result: Dictionary, limit: int) -> void:
	var ranked: Array = result.get("ranked_results", [])
	tests._log("  top robust results:")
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


static func _print_runtime(tests: Node, label: String, result: Dictionary) -> void:
	var elapsed_ms := float(result.get("elapsed_ms", 0.0))
	var simulations := int(result.get("simulations_run", 0))
	var sims_per_second := 0.0
	if elapsed_ms > 0.0:
		sims_per_second = float(simulations) * 1000.0 / elapsed_ms
	tests._log("  runtime %s: %d simulations in %.1f ms (%.1f sims/sec), own=%d opponent=%d" % [
		label,
		simulations,
		elapsed_ms,
		sims_per_second,
		int(result.get("own_candidates_considered", 0)),
		int(result.get("opponent_candidates_considered", 0)),
	])


static func _one_hp_zergling_vs_marine_state() -> Dictionary:
	var marine := _make_unit(1, "res://src/unit/definitions/marine.tres", Vector2i(0, 0))
	var zergling := _make_unit(2, "res://src/unit/definitions/zergling.tres", Vector2i(-2, 1))
	zergling["health"] = 1
	return {
		"scenario_id": "test_opponent_response_predictive_shot",
		"hex_radius": 5,
		"groups": [
			{"name": "terran", "resources": {}, "units": [marine]},
			{"name": "zerg", "resources": {}, "units": [zergling]},
		],
		"tile_resources": {},
	}


static func _pure_state_from_scenario(scenario_id: String) -> Dictionary:
	var scenario: Dictionary = Scenarios.get_scenario_by_id(scenario_id)
	if scenario.is_empty():
		return {}
	var groups: Array = []
	var next_unit_id := 1
	for group_variant in scenario.get("groups", []):
		if not (group_variant is Dictionary):
			continue
		var source_group: Dictionary = group_variant
		var units: Array = []
		for spec_variant in source_group.get("units", []):
			if not (spec_variant is Dictionary):
				continue
			var spec: Dictionary = spec_variant
			var def_path := str(spec.get("def_path", ""))
			var cell := _cell_from_variant(spec.get("cell", Vector2i.ZERO))
			var unit := _make_unit(next_unit_id, def_path, cell)
			if spec.has("health"):
				unit["health"] = int(spec.get("health", unit.get("health", 2)))
			if spec.has("energy"):
				unit["energy"] = int(spec.get("energy", unit.get("energy", 0)))
			units.append(unit)
			next_unit_id += 1
		groups.append({
			"name": str(source_group.get("name", "")),
			"ai": bool(source_group.get("ai", false)),
			"resources": source_group.get("resources", {}).duplicate(true),
			"units": units,
		})
	return {
		"scenario_id": scenario_id,
		"hex_radius": 5,
		"groups": groups,
		"tile_resources": scenario.get("tile_resources", {}).duplicate(true),
	}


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


static func _single_target(actions: Array) -> Vector2i:
	if actions.size() != 1 or not (actions[0] is Dictionary):
		return Vector2i(999, 999)
	return _cell_from_variant((actions[0] as Dictionary).get("end_point", []))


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
	return Vector2i.ZERO


static func _focus_state() -> Dictionary:
	var state := _one_hp_zergling_vs_marine_state()
	var friendly: Array = state.groups[0].units
	friendly.append(_make_unit(3, friendly[0].def_path, Vector2i.ZERO))
	var enemy: Array = state.groups[1].units
	enemy[0].cell = [-1, 0]
	enemy[0].health = 3
	enemy.append(_make_unit(4, enemy[0].def_path, Vector2i(1, 0)))
	enemy[1].health = 2
	return state


static func _test_joint_focus(tests: Node) -> bool:
	var state := _focus_state()
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	var original := GameplayAI.choose_actions(state, "terran", "zerg", settings)
	settings.joint_edits = true
	var edited := GameplayAI.choose_actions(state, "terran", "zerg", settings)
	var info: Dictionary = edited.diagnostics.get("joint_edit", {})
	if info.get("kind") != "focus" or original.diagnostics.get("joint_edit", {}) != {}:
		tests._fail("expected coordinated focus only when enabled")
		return false
	var hold := []
	for id in [2, 4]:
		for action in PureStateLegalActions.get_legal_actions(state, id):
			if action.action_key == "reload":
				hold.append(action)
	if hold.size() != 2:
		tests._fail("expected two legal stationary replies")
		return false
	var scores := []
	for orders in [info.base, [info.added[0], info.base[1]], [info.base[0], info.added[1]], info.added]:
		for action in orders:
			if action not in PureStateLegalActions.get_legal_actions(state, action.unit_id):
				tests._fail("illegal coordinated order")
				return false
		var result := PureStateSimulator.simulate_turn(state, {"terran": orders, "zerg": hold})
		scores.append(PureStateEvaluator.evaluate(result.next_state, "terran"))
	tests._log("T08 base, A, B, AB %s" % [scores])
	if scores[1] > scores[0] or scores[2] > scores[0] or scores[3] <= scores[0]:
		tests._fail("both edits must be necessary for better value against the same reply")
		return false
	return _check_edit(tests, state, original, edited)


static func _check_edit(tests: Node, state: Dictionary, original: Dictionary, edited: Dictionary) -> bool:
	var before: Dictionary = original.diagnostics
	var after: Dictionary = edited.diagnostics
	var info: Dictionary = after.joint_edit
	tests._log("T08 %s pairs=%d tries=%d sims=%d->%d worst=%f->%f added=%s removed=%s" % [
		info.kind, info.pairs, info.combinations, before.simulations_run, after.simulations_run,
		before.best_worst_case_score, after.best_worst_case_score,
		_plan_summary(info.added), _plan_summary(info.removed)])
	for i in range(2):
		var action: Dictionary = info.added[i]
		if action == info.base[i] or action not in PureStateLegalActions.get_legal_actions(
			state, action.unit_id
		):
			tests._fail("expected two changed legal orders")
			return false
	var old_rows: Array = before.ranked_results.map(func(row): return row.actions)
	var new_rows: Array = after.ranked_results.map(func(row): return row.actions)
	if old_rows.size() != 4 or new_rows.size() != 4 or after.simulations_run > 16 \
			or info.added in old_rows or info.added not in new_rows \
			or info.removed not in old_rows or info.removed in new_rows:
		tests._fail("expected one distinct substitution inside the same 4×4 budget")
		return false
	return true


static func _test_split(tests: Node) -> bool:
	var state := _focus_state()
	var enemy: Array = state.groups[1].units
	enemy[0].health = 1
	enemy.append(_make_unit(5, enemy[0].def_path, Vector2i(0, -1)))
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	var original := GameplayAI.choose_actions(state, "terran", "zerg", settings)
	settings.joint_edits = true
	var edited := GameplayAI.choose_actions(state, "terran", "zerg", settings)
	var info: Dictionary = edited.diagnostics.joint_edit
	if info.get("kind") != "split" or info.added[0].end_point == info.added[1].end_point:
		tests._fail("expected two distinct threats covered by changed shots: %s" % info)
		return false
	return _check_edit(tests, state, original, edited)


static func _test_escape(tests: Node) -> bool:
	var state := _one_hp_zergling_vs_marine_state()
	var friendly: Array = state.groups[1].units
	friendly.append(_make_unit(3, friendly[0].def_path, Vector2i(-2, 1)))
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	var original := GameplayAI.choose_actions(state, "zerg", "terran", settings)
	settings.joint_edits = true
	var edited := GameplayAI.choose_actions(state, "zerg", "terran", settings)
	var info: Dictionary = edited.diagnostics.joint_edit
	if info.get("kind") != "escape" or info.added[0].end_point == info.added[1].end_point:
		tests._fail("expected adjacent allies to escape to separate cells")
		return false
	for action in info.added:
		if HexGrid.hex_distance(0, 0, action.end_point[0], action.end_point[1]) <= 2:
			tests._fail("each order should increase distance to the marine")
			return false
	return _check_edit(tests, state, original, edited)


static func _test_joint_trace(tests: Node) -> bool:
	var settings := GameplayAI.handwritten_settings(8, 2, 8, 4)
	settings.joint_edits = true
	var state := _focus_state()
	var plain := GameplayAI.choose_actions(state, "terran", "zerg", settings)
	settings.trace_replacements = true
	var traced := GameplayAI.choose_actions(state, "terran", "zerg", settings)
	var trace: Dictionary = traced.diagnostics.replacement_trace
	var info: Dictionary = trace.get("joint_edits", {})
	if trace.get("generated") != {"own": plain.diagnostics.own_source_candidates, "opponent": plain.diagnostics.opponent_source_candidates}:
		tests._fail("trace should count generated plans before width limits")
		return false
	if trace.ranked.size() != 2 or trace.selected_rank != 0 or trace.selected_actions != plain.actions or trace.selected_score != plain.diagnostics.best_worst_case_score:
		tests._fail("expected the winning edit to lead the two ranked rows")
		return false
	for i in trace.ranked.size():
		for key in ["actions", "proposal_score", "worst_case_score", "average_score", "pruned", "worst_response_actions"]:
			if trace.ranked[i].get(key) != plain.diagnostics.ranked_results[i][key]:
				tests._fail("trace omitted or changed %s at rank %d" % [key, i])
				return false
	if not info.get("eligible") or info.slot != 1 or not info.replaced or not info.selected:
		tests._fail("expected second own slot replaced and selected: %s" % [info])
		return false
	if info.get("added") != traced.actions or info.get("removed") != plain.diagnostics.joint_edit.removed:
		tests._fail("expected both sides of the winning edit")
		return false
	if traced.actions != plain.diagnostics.joint_edit.added or plain.diagnostics.has("replacement_trace"):
		tests._fail("expected opt-in trace of the actual selected edit")
		return false
	traced.diagnostics.erase("replacement_trace")
	for decision in [plain, traced]:
		decision.diagnostics.erase("elapsed_ms")
	if plain.actions != traced.actions or plain.diagnostics != traced.diagnostics:
		tests._fail("tracing changed joint search or selection")
		return false
	return true


static func _test_unchanged_orders(tests: Node) -> bool:
	var settings := GameplayAI.handwritten_settings(8, 2, 8, 4)
	var state := _one_hp_zergling_vs_marine_state()
	var control := GameplayAI.new().plan_turn(state, "inert", 1, "terran", "zerg", settings)
	for flag in ["joint_edits", "distinct_threats"]:
		var options := settings.merged({flag: true}, true)
		var plain := GameplayAI.new().plan_turn(state, "inert", 1, "terran", "zerg", options)
		options.trace_replacements = true
		var trial := GameplayAI.new().plan_turn(state, "inert", 1, "terran", "zerg", options)
		var trace: Dictionary = trial.diagnostics.replacement_trace
		var info: Dictionary = trace[flag]
		if trace.get("considered") != {"own": 2, "opponent": 4} or trace.simulations_run != plain.diagnostics.simulations_run:
			tests._fail("expected bounded candidates and actual search work for %s" % flag)
			return false
		trial.diagnostics.erase("replacement_trace")
		for decision in [plain, trial]:
			decision.diagnostics.erase("elapsed_ms")
		if trial.diagnostics != plain.diagnostics or trace.selected_actions != plain.actions:
			tests._fail("tracing changed an inert decision for %s" % flag)
			return false
		if trial.actions != control.actions or info.replaced:
			tests._fail("expected unchanged orders for a lone Marine with %s" % flag)
			return false
		if flag == "joint_edits" and (not info.eligible or info.selected or info.reason != "insufficient_units"):
			tests._fail("an available own slot still requires two units to edit")
			return false
		if flag == "distinct_threats" and (info.eligible or info.reason != "no_redundant_attack"):
			tests._fail("expected no redundant attack to replace")
			return false
	return true
