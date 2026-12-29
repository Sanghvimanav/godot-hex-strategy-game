extends RefCounted
## End-to-end tests for bounded simultaneous opponent-response search.

const Dev = preload("res://tools/vanguard_development.gd")
const TraceParity = preload("res://tests/trace_parity.gd")
const PureStateOpponentResponseSearch = preload("res://src/simulation/pure_state_opponent_response_search.gd")
const PureStateOneTurnSearch = preload("res://src/simulation/pure_state_one_turn_search.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")


static func run_all(tests: Node) -> bool:
	var ok := _test_joint_focus(tests)
	ok = _test_deadline_replay(tests) and ok
	ok = _test_widening(tests) and ok
	ok = _test_retain_attack(tests) and ok
	ok = _test_retain_attack(tests, true) and ok
	ok = _test_duel_fix(tests) and ok
	ok = _test_early_return(tests) and ok
	ok = _test_race(tests) and ok
	ok = _test_hold(tests) and ok
	ok = _test_formation_cache(tests) and ok
	ok = _test_cover_cache(tests) and ok
	ok = _test_joint_trace(tests) and ok
	ok = _test_retain_joint(tests) and ok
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
	return TraceParity.check(tests, plain, traced, "joint_edits")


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
		if not TraceParity.check(tests, plain, trial, flag):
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


static func _test_retain_joint(tests: Node) -> bool:
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	# Development openings. The old replacement dropped the winner on 191757.
	for seed_id in [191757, 175919, 239271]:
		var state := PureStateArenaSuite.build_generated_state(seed_id, "validation", "compact_v1")
		PureStateCommandHexRules.ensure_command_hexes(state, "terran", "zerg")
		var view := GameplayAI.new().observe(state, "rollout", 1, "zerg")
		var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
		var baseline := GameplayAI.choose_actions(view, "zerg", "terran", settings)
		settings.retain_joint = true
		var trial := GameplayAI.choose_actions(view, "zerg", "terran", settings)
		settings.trace_replacements = true
		var repeat := GameplayAI.choose_actions(view, "zerg", "terran", settings)
		if not baseline.valid or not trial.valid or not repeat.valid or baseline.diagnostics.has("retain_joint"):
			tests._fail("retain_joint must be opt-in")
			return false
		var after: Dictionary = trial.diagnostics
		var before: Dictionary = baseline.diagnostics
		if trial.actions != baseline.actions or trial.actions != repeat.actions or after.ranked_results != repeat.diagnostics.ranked_results:
			tests._fail("losing edit displaced winner or tracing changed ranking")
			return false
		for row in before.ranked_results:
			if row not in after.ranked_results:
				tests._fail("retain_joint changed a baseline row")
				return false
		var added := int(seed_id != 191757)
		var cost := int(after.simulations_run) - int(before.simulations_run)
		if after.retain_joint.reason != ("added" if added else "budget") or after.ranked_results.size() != before.ranked_results.size() + added:
			tests._fail("reserve a full reply row before adding an edit")
			return false
		if cost != {191757: 0, 175919: 4, 239271: 1}[seed_id] or after.simulations_run > 16:
			tests._fail("unexpected budget skip, full row or pruned row cost")
			return false
		if seed_id == 191757:
			for override in [{"joint_edits": true}, {"selective_depth": true}, {"distinct_threats": true},
					{"own_max_plans": 2}, {"opponent_max_plans": 2}, {"exploration_profile": "light"}]:
				if GameplayAI.choose_actions(view, "zerg", "terran", settings.merged(override, true)).valid:
					tests._fail("incompatible retain_joint setting accepted")
					return false
	tests._pass("retain_joint preserves baseline rows within 16 simulations")
	return true


static func _test_retain_attack(tests: Node, duel := false) -> bool:
	var shooter := _make_unit(1, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var target := _make_unit(2, "res://src/unit/definitions/scout.tres", Vector2i(2, 0))
	var state := {
		"hex_radius": 4, "tile_resources": {}, "command_hexes": {"zerg": [-4, 2], "terran": [4, -1]},
		"groups": [{"name": "zerg", "units": [shooter]}, {"name": "terran", "units": [target]}],
	}
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	var base := GameplayAI.new().plan_turn(state, "test", 1, "zerg", "terran", settings)
	settings.retain_attack = true
	if duel:
		settings.duel_fix = true
	var trial := GameplayAI.new().plan_turn(state, "test", 1, "zerg", "terran", settings)
	var direct := func(row): return row.actions[0].action_key == "attack_hydralisk" and row.actions[0].end_point == [2, 0]
	if base.diagnostics.ranked_results.any(direct) or not trial.diagnostics.ranked_results.any(direct) \
			or trial.diagnostics.simulations_run > 16 or trial.diagnostics.retain_attack.replacements != 1:
		tests._fail("retain a legal direct shot missing from Vanguard within the simulation budget")
		return false
	if not direct.call(trial) or base.actions == trial.actions:
		tests._fail("GameplayAI should select the restored attack when the shooter can survive")
		return false
	var covering := func(row): return row.actions[0].action_key == "attack_hydralisk" and row.actions[0].end_point == [1, 1]
	if not trial.diagnostics.ranked_results.any(covering):
		tests._fail("retain the lead shot at the moving target's destination as well")
		return false
	shooter.health = 1
	var escape := GameplayAI.new().plan_turn(state, "test", 1, "zerg", "terran", settings)
	if not escape.diagnostics.ranked_results.any(direct) or escape.actions[0].action_key != "move_short":
		tests._fail("a lethal return shot should still favor escape")
		return false
	shooter.health = shooter.max_health
	state.command_hexes.zerg = [1, 1]
	var defense := GameplayAI.new().plan_turn(state, "test", 1, "zerg", "terran", settings)
	if not defense.diagnostics.ranked_results.any(direct) or not covering.call(defense):
		tests._fail("urgent Command defense should beat a direct attack")
		return false
	tests._pass("attack retention restores a missing direct shot")
	return true

static func _test_duel_fix(tests: Node) -> bool:
	var shooter := _make_unit(1, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var scout := _make_unit(2, "res://src/unit/definitions/scout.tres", Vector2i(2, 0))
	var worker := _make_unit(3, "res://src/unit/definitions/shardling.tres", Vector2i(0, 2))
	worker.health = 1
	var marine := _make_unit(4, "res://src/unit/definitions/marine.tres", Vector2i(2, 1))
	var state := {
		"hex_radius": 4, "tile_resources": {}, "command_hexes": {"zerg": [-4, 2], "terran": [4, -1]},
		"groups": [{"name": "zerg", "units": [shooter, worker]}, {"name": "terran", "units": [scout, marine]}],
	}
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	settings.retain_attack = true
	var control := GameplayAI.new().plan_turn(state, "duel", 1, "zerg", "terran", settings)
	settings.duel_fix = true
	var trial := GameplayAI.new().plan_turn(state, "duel", 1, "zerg", "terran", settings)
	var direct := func(row): return row.actions[0].action_key == "attack_hydralisk" and row.actions[0].end_point == [2, 0]
	var before: Array = control.diagnostics.ranked_results.filter(direct)
	var after: Array = trial.diagnostics.ranked_results.filter(direct)
	if before.size() != 1 or after.size() != 1 or before[0].actions[1].end_point != [1, 1] \
			or after[0].actions[1].end_point != worker.cell or not trial.diagnostics.duel_fix.active \
			or trial.diagnostics.simulations_run > 16 or trial.diagnostics.retain_attack.replacements != 1:
		tests._fail("pair the direct shot with a worker order outside the Marine's lethal attack")
		return false
	worker.cell = [-1, 3]
	marine.cell = [1, 3]
	settings.duel_fix = false
	control = GameplayAI.new().plan_turn(state, "duel", 1, "zerg", "terran", settings)
	settings.duel_fix = true
	trial = GameplayAI.new().plan_turn(state, "duel", 1, "zerg", "terran", settings)
	if control.actions[0].action_key != "reload" or not direct.call(trial) \
			or trial.actions[1].end_point != worker.cell or not trial.diagnostics.duel_fix.active:
		tests._fail("GameplayAI should choose a safe joint attack over reloading")
		return false
	tests._pass("duel fix protects a companion in the retained attack")
	return true


static func _test_early_return(tests: Node) -> bool:
	var defender := _make_unit(1, "res://src/unit/definitions/marine.tres", Vector2i.ZERO)
	var runner := _make_unit(2, "res://src/unit/definitions/shardling.tres", Vector2i(-2, 1))
	var state := {
		"hex_radius": 3, "command_hexes": {"terran": [-3, 0], "zerg": [3, 0]}, "tile_resources": {},
		"groups": [{"name": "terran", "units": [defender]}, {"name": "zerg", "units": [runner]}],
	}
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	var control := GameplayAI.new().plan_turn(state, "return", 1, "terran", "zerg", settings)
	settings.early_return = true
	var trial := GameplayAI.new().plan_turn(state, "return", 1, "terran", "zerg", settings)
	var closes := func(row): return row.actions[0].action_key == "move_short" and row.actions[0].end_point == [-1, 0]
	if closes.call(control) or not control.diagnostics.ranked_results.any(closes) or not closes.call(trial) \
			or not trial.diagnostics.early_return.active or trial.diagnostics.simulations_run > 16:
		tests._fail("a visible two-move threat should favor the existing return into contest range")
		return false
	var seat := GameplayAI.new()
	seat.observe(state, "hidden", 1, "terran")
	runner.cell = [-3, 1]
	var hidden := seat.plan_turn(state, "hidden", 2, "terran", "zerg", settings)
	if not hidden.observation.groups[1].units.is_empty() or hidden.diagnostics.early_return.active:
		tests._fail("a remembered runner alone should not trigger a return")
		return false
	runner.cell = [-2, 1]
	defender.health = 1
	state.groups[1].units.append(_make_unit(3, "res://src/unit/definitions/hydralisk.tres", Vector2i(1, 0)))
	var danger := GameplayAI.new().plan_turn(state, "danger", 1, "terran", "zerg", settings)
	if danger.diagnostics.early_return.active or closes.call(danger):
		tests._fail("a lethal shot on the landing must rule out the early-return bonus")
		return false
	defender.health = defender.max_health
	state.groups[1].units = [runner]
	state.command_hexes.terran = [-2, 0]
	for position in [[0, 1], [-1, 0], [-2, 0]]:
		runner.cell = position
		var reference := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
		var baseline := GameplayAI.new().plan_turn(state, "guard", 1, "terran", "zerg", reference)
		var unchanged := GameplayAI.new().plan_turn(state, "guard", 1, "terran", "zerg", settings)
		if unchanged.actions != baseline.actions or unchanged.diagnostics.early_return.active:
			tests._fail("preserve normal play and urgent Command defense outside the two-move window")
			return false
	tests._pass("a visible two-move threat justifies an early return to Command")
	return true


static func _test_formation_cache(tests: Node) -> bool:
	var state := _focus_state()
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	var trial := settings.duplicate(true)
	trial.cache_formation = true
	for side in ["terran", "zerg"]:
		var other := "terran" if side == "zerg" else "zerg"
		var a := GameplayAI.new().plan_turn(state, "formation", 1, side, other, settings)
		var b := GameplayAI.new().plan_turn(state, "formation", 1, side, other, trial)
		if not b.valid or b.diagnostics.get("formation_reuses", 0) < 1 or a.diagnostics.has("formation_reuses"):
			tests._fail("formation reuse must be opt-in and active across replies")
			return false
		if a.actions != b.actions or a.diagnostics.ranked_results != b.diagnostics.ranked_results \
				or a.diagnostics.simulations_run != b.diagnostics.simulations_run:
			tests._fail("formation reuse changed the search result")
			return false
	# A previously computed penalty must never leak to an ineligible reply.
	var spread = preload("res://src/simulation/spread_out.gd")
	var cache := {"cost": 40.0, "reuses": 0}
	var view := {"observer_group": "zerg"}
	var leaf := {"terminal": 0, "total": 57.25}
	for condition in [{"valid": false}, {"terminal": 1}, {"draw": true}, {"termination_reason": "capture"}]:
		var excluded := leaf.duplicate()
		excluded.merge(condition, true)
		if spread.adjust(view, "zerg", [], [], excluded, cache) != excluded or cache.reuses != 0:
			tests._fail("formation reuse bypassed a leaf guard")
			return false
	var adjusted: Dictionary = spread.adjust(view, "zerg", [], [], leaf, cache)
	if adjusted.total != 17.25 or adjusted.spread_out != -40.0 or leaf.total != 57.25 or cache.reuses != 1:
		tests._fail("formation reuse must apply only the cost to a fresh score")
		return false
	trial.erase("spread_out")
	if GameplayAI.new().plan_turn(state, "formation", 1, "terran", "zerg", trial).valid:
		tests._fail("formation reuse requires spread_out")
		return false
	return true


static func _test_cover_cache(tests: Node) -> bool:
	var state := _focus_state()
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	settings.cache_formation = true
	var trial := settings.duplicate(true)
	trial.cache_cover_fire = true
	for side in ["terran", "zerg"]:
		var other := "terran" if side == "zerg" else "zerg"
		var a := GameplayAI.new().plan_turn(state, "cover", 1, side, other, settings)
		var b := GameplayAI.new().plan_turn(state, "cover", 1, side, other, trial)
		if not b.valid or b.diagnostics.get("cover_reuses", 0) < 1 or a.diagnostics.has("cover_reuses"):
			tests._fail("cover reuse must be opt-in and active across replies")
			return false
		if a.actions != b.actions or a.diagnostics.ranked_results != b.diagnostics.ranked_results \
				or a.diagnostics.simulations_run != b.diagnostics.simulations_run:
			tests._fail("cover reuse changed the search result")
			return false
	var cover = preload("res://src/simulation/cover_fire.gd")
	var cache := {"hits": 1, "reuses": 0}
	var leaf := {"terminal": 0, "total": 2.75}
	var replies := [{}, {}, {}]
	for condition in [{"valid": false}, {"terminal": 1}, {"draw": true}, {"termination_reason": "capture"}]:
		var excluded := leaf.duplicate()
		excluded.merge(condition, true)
		if cover.adjust({}, "zerg", [], replies, excluded, cache) != excluded or cache.reuses != 0:
			tests._fail("cover reuse bypassed a leaf guard")
			return false
	if cover.adjust({}, "zerg", [], [], leaf, cache) != leaf or cache.reuses != 0:
		tests._fail("empty replies must not use cached hits")
		return false
	var adjusted: Dictionary = cover.adjust({}, "zerg", [], replies, leaf, cache)
	if adjusted.total != 6.75 or adjusted.cover_fire != 4.0 or leaf.total != 2.75 or cache.reuses != 1:
		tests._fail("cover reuse must apply the bonus to a fresh score")
		return false
	trial.erase("cover_fire")
	if GameplayAI.new().plan_turn(state, "cover", 1, "terran", "zerg", trial).valid:
		tests._fail("cover reuse requires cover_fire")
		return false
	return true


static func _test_race(tests: Node) -> bool:
	var guard = preload("res://src/simulation/fog_guard.gd")
	var runner := _make_unit(1, "res://src/unit/definitions/marine.tres", Vector2i.ZERO)
	var enemy := _make_unit(2, "res://src/unit/definitions/shardling.tres", Vector2i.ZERO)
	var view := {"observer_group": "terran", "turn_number": 2,
		"command_hexes": {"terran": [-3, 0], "zerg": [3, 0]},
		"groups": [{"name": "terran", "units": [runner]}, {"name": "zerg", "units": [enemy]}]}
	var forward := {"action_key": "move_short", "unit_id": 1, "end_point": [1, 0]}
	var back := {"action_key": "move_short", "unit_id": 1, "end_point": [-1, 0]}
	var rows := [{"actions": [back]}, {"actions": [forward]}]
	var replies := [{"actions": []}]
	var race: Dictionary = guard.race_runner(view, "terran", rows, replies)
	var leaf := {"total": 0.0, "terminal": 0, "raw_objective": 0, "draw": false, "termination_reason": ""}
	if race.is_empty() or guard.adjust(view, "terran", [back], replies, leaf, true).total <= 0 \
			or guard.adjust(view, "terran", [back], replies, leaf, true, race).total != 0:
		tests._fail("decline nonurgent credit for diverting the only equal-distance runner")
		return false
	if not guard.race_runner(view, "terran", [rows[0]], replies).is_empty():
		tests._fail("no ranked advance available")
		return false
	for cell in [[-1, 0], [-3, 0], [1, 0]]:
		enemy.cell = cell
		if not guard.race_runner(view, "terran", rows, replies).is_empty():
			tests._fail("preserve defense outside equal races")
			return false
	enemy.cell = [0, 0]
	var entry := {"action_key": "fast_move", "unit_id": 2, "end_point": [-3, 0]}
	if not guard.race_runner(view, "terran", rows, [{"actions": [entry]}]).is_empty():
		tests._fail("modeled entry takes priority")
		return false
	var second := _make_unit(3, runner.def_path, Vector2i.ZERO)
	view.groups[0].units.append(second)
	if not guard.race_runner(view, "terran", rows, replies).is_empty():
		tests._fail("tied leaders must not suppress multiple defenders")
		return false
	second.cell = [-2, 0]
	var defend := {"action_key": "move_short", "unit_id": 3, "end_point": [-3, 0]}
	var other: Dictionary = guard.adjust(view, "terran", [defend], replies, leaf, true)
	if other.total <= 0 or guard.adjust(view, "terran", [back, defend], replies, leaf, true, race) != other:
		tests._fail("preserve other defenders' coverage")
		return false
	view.groups[1].units.clear()
	if not guard.race_runner(view, "terran", rows, replies).is_empty():
		tests._fail("no visible threat")
		return false
	return true


static func _test_hold(tests: Node) -> bool:
	var marine := "res://src/unit/definitions/marine.tres"
	var holder := _make_unit(1, marine, Vector2i(3, 0))
	var buddy := _make_unit(2, marine, Vector2i(0, 0))
	var enemy := _make_unit(3, "res://src/unit/definitions/hydralisk.tres", Vector2i(-1, 1))
	var view := {"observer_group": "terran", "command_hexes": {"terran": [-3, 0], "zerg": [3, 0]},
		"hex_radius": 3, "tile_resources": {},
		"groups": [{"name": "terran", "units": [holder, buddy]}, {"name": "zerg", "units": [enemy]}]}
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	settings.retain_hold = true
	var result := GameplayAI.choose_actions(view, "terran", "zerg", settings)
	if not result.valid or not result.diagnostics.has("retain_hold") or result.diagnostics.simulations_run > 16:
		tests._fail("missing bounded hold search")
		return false
	var sim := PureStateGameRollout.resolve_joint_turn(view, "terran", result.actions, "zerg", [])
	if sim.outcome.winner != "terran" or sim.outcome.termination_reason != "command_hex_capture":
		tests._fail("select a winning hold when uncontested")
		return false
	var moves := PureStateLegalActions.get_legal_actions(view, 1).filter(
		func(a): return Actions.get_action_type(a.action_key) in TurnExecutionCore.MOVE_TYPES)
	var companion: Dictionary = PureStateLegalActions.get_legal_actions(view, 2).front()
	var rows := moves.map(func(a): return {"actions": [a, companion], "proposal_score": 0.0})
	var before := rows.duplicate(true)
	var held := PureStateOpponentResponseSearch._hold_candidate(view, "terran", "zerg", rows)
	if held.is_empty() or held.actions[1] != companion or held.actions[0] in moves or before != rows \
			or held.actions[0] not in PureStateLegalActions.get_legal_actions(view, 1):
		tests._fail("hold must replace only a departing holder with a legal stationary order")
		return false
	rows[1] = held
	if not PureStateOpponentResponseSearch._hold_candidate(view, "terran", "zerg", rows).is_empty():
		tests._fail("do not duplicate an existing hold")
		return false
	holder.cell = [2, 0]
	if not PureStateOpponentResponseSearch._hold_candidate(view, "terran", "zerg", before).is_empty():
		tests._fail("do not force a hold off the objective")
		return false
	view.groups[0].units[0] = _make_unit(1, "res://src/unit/definitions/baneling.tres", Vector2i(3, 0))
	var options := PureStateLegalActions.get_legal_actions(view, 1)
	var departures := options.filter(func(a): return a.action_key == "move_short")
	var plans := departures.map(func(a): return {"actions": [a, companion], "proposal_score": 0.0})
	var blast := options.filter(func(a): return a.action_key == "explode")
	if plans.size() < 3 or blast.is_empty():
		tests._fail("expected departure and explosive options")
		return false
	plans[2].actions[0] = blast.front()
	var safe := PureStateOpponentResponseSearch._hold_candidate(view, "terran", "zerg", plans, true)
	if safe.is_empty() or safe.actions[0].action_key != "reload" or safe.actions[1] != companion:
		tests._fail("a lethal stationary order cannot preserve the holder")
		return false
	if PureStateOpponentResponseSearch._can_hold("spawn_fester_zergling", 3, true) \
			or not PureStateOpponentResponseSearch._can_hold("spawn_fester_zergling", 4, true):
		tests._fail("spawn must leave positive health")
		return false
	settings.survive_hold = true
	result = GameplayAI.choose_actions(view, "terran", "zerg", settings)
	if not result.valid or not result.diagnostics.retain_hold.get("survive_hold", false) or result.diagnostics.simulations_run > 16:
		tests._fail("missing bounded survival search")
		return false
	sim = PureStateGameRollout.resolve_joint_turn(view, "terran", result.actions, "zerg", [])
	if sim.outcome.winner != "terran":
		tests._fail("preserve a winning explosive holder")
		return false
	settings.retain_hold = false
	if GameplayAI.choose_actions(view, "terran", "zerg", settings).valid:
		tests._fail("survive_hold requires retain_hold")
		return false
	return true


static func _test_widening(tests: Node) -> bool:
	var world: Dictionary = PureStateArenaSuite._make_pair_jobs(710029, "validation", "compact_v1")[0].state
	var view := GameplayAI.new().observe(world, "test", 1, "zerg")
	view.turn_number = 1
	var policy := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	policy.cache_formation = true
	policy.cache_cover_fire = true
	policy.own_max_plans = 12
	if GameplayAI.choose_actions(view, "zerg", "terran", policy).valid:
		tests._fail("legacy profile accepted a changed width")
		return false
	policy.strength_widen = true
	var wide := GameplayAI.choose_actions(view, "zerg", "terran", policy, func(): return false)
	if not wide.valid or wide.diagnostics.own_candidates_considered < 12 or wide.diagnostics.simulations_run <= 16:
		tests._fail("strength trial must evaluate more than 16 simulations")
		return false
	if GameplayAI.choose_actions(view, "zerg", "terran", policy).valid:
		tests._fail("uninterruptible strength expansion")
		return false
	policy.retain_hold = true
	if GameplayAI.choose_actions(view, "zerg", "terran", policy, func(): return false).valid:
		tests._fail("unfrozen strength flags")
		return false
	var runner = preload("res://tools/vanguard_strength.gd")
	var calls := [0]
	var partial: Dictionary = runner._expand(view, "zerg", "terran", func():
		calls[0] += 1
		return calls[0] >= 5)
	if not partial.valid or partial.diagnostics.strength.widths != [4] or partial.diagnostics.strength.stop != "deadline":
		tests._fail("discard interrupted rankings")
		return false
	var first: Dictionary = runner.plan_turn(GameplayAI.new(), world, "test", 1, "zerg", "terran")
	var second: Dictionary = runner.plan_turn(GameplayAI.new(), world, "test", 1, "zerg", "terran")
	if not first.valid or not second.valid or first.actions != second.actions \
			or first.diagnostics.strength.widths != second.diagnostics.strength.widths \
			or first.diagnostics.strength.total_simulations <= 16:
		tests._fail("repeat completed strength search")
		return false
	var immediate: Dictionary = runner._expand(view, "zerg", "terran", func(): return true)
	if not immediate.valid or immediate.actions != partial.actions or immediate.diagnostics.strength.widths != [4] \
			or partial.diagnostics.strength.interrupted_simulations != 1 \
			or partial.diagnostics.strength.total_simulations != immediate.diagnostics.simulations_run + 1:
		tests._fail("count interrupted simulations without changing the completed choice")
		return false
	for elapsed in [5000000, 5000001]:
		var ticks := [0, 4500000, elapsed]
		var timed: Dictionary = runner._timed(GameplayAI.new(), world, "test", 1, "zerg", "terran", func(): return ticks.pop_front())
		if timed.valid != (elapsed == 5000000) or (not timed.valid and timed.error != "strength_deadline"):
			tests._fail("reject any decision over five seconds")
			return false
	var planner = preload("res://tools/vanguard_strength_planner.gd").new(GameplayAI.new())
	var config: Dictionary = runner.settings()
	var bad := config.duplicate(true)
	bad.erase("cover_fire")
	if planner.plan_turn(world, "test", 1, "zerg", "terran", bad).valid or not planner.trace.is_empty():
		tests._fail("reject differing rollout policy")
		return false
	var planned: Dictionary = planner.plan_turn(world, "test", 1, "zerg", "terran", config)
	if not planned.valid or planned.actions != first.actions or planned.settings != config \
			or planner.trace.size() != 1 or planned.diagnostics.simulations_run != first.diagnostics.strength.total_simulations:
		tests._fail("rollout must count all completed search iterations")
		return false
	return true


static func _test_deadline_replay(tests: Node) -> bool:
	var world := _one_hp_zergling_vs_marine_state()
	var ticks := [0, 0, 0, 0, 0, 4500000, 4500001]
	var timed := Dev.Strength._timed(GameplayAI.new(), world, "rollout", 1, "zerg", "terran",
			func(): return ticks.pop_front())
	var full := Dev.Strength._timed(GameplayAI.new(), world, "rollout", 1, "zerg", "terran",
			func(): return 0)
	var work: Dictionary = timed.diagnostics.strength
	if work.widths != [4] or work.interrupted_simulations != 1 or work.deadline_poll != 5 \
			or full.actions == timed.actions or full.diagnostics.strength.total_simulations == work.total_simulations:
		tests._fail("deadline fixture must distinguish fresh orders and work from unrestricted widening")
		return false
	var control := ArenaPlaytestScenario.search_settings("balanced", "handwritten")
	var opponent := GameplayAI.new().plan_turn(world, "rollout", 1, "terran", "zerg", control)
	var row := {"turn": 1, "state_before": world, "zerg_actions": timed.actions,
			"terran_actions": opponent.actions, "zerg_search_simulations": work.total_simulations,
			"terran_search_simulations": opponent.diagnostics.simulations_run}
	var errors := []
	var audit := func() -> bool:
		return Dev._audit_strength([row], "zerg", control, Dev.Strength.settings(), [work],
				[{"zerg": 4501, "terran": 100}], GameplayAI, errors.append)
	if not audit.call() or row.retention_audit.changed:
		tests._fail("fresh planning must reproduce the last complete orders and interrupted simulations")
		return false
	row.zerg_actions = full.actions
	if audit.call() or not errors.back().contains("order mismatch"):
		tests._fail("reject substituted orders")
		return false
	row.zerg_actions = timed.actions
	work.deadline_poll += 1
	if audit.call() or not errors.back().contains("simulation mismatch"):
		tests._fail("reject altered cutoff even when orders agree")
		return false
	work.deadline_poll -= 1
	work.interrupted_simulations = 0
	if audit.call() or not errors.back().contains("work mismatch"):
		tests._fail("reject altered partial work even when totals agree")
		return false
	return true
