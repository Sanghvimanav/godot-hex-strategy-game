extends RefCounted

const PureStateCommandHexRules = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const PureStateGameRollout = preload("res://src/simulation/pure_state_game_rollout.gd")
const PureStatePlans = preload("res://src/simulation/pure_state_plans.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")


static func run_all(tests: Node) -> bool:
	var ok := true
	ok = _test_search_hold(tests) and ok
	ok = _test_partial_elimination(tests) and ok
	ok = _test_paired_outcomes(tests) and ok
	ok = _test_elimination_on_capture(tests) and ok
	ok = _test_command_hexes_use_opposite_back_edges(tests) and ok
	ok = _test_command_hexes_follow_rotated_deployment(tests) and ok
	ok = _test_capture_requires_one_complete_turn_and_same_unit(tests) and ok
	ok = _test_simultaneous_capture_is_a_draw(tests) and ok
	ok = _test_objective_advance_survives_proposal_pruning(tests) and ok
	return ok


static func _test_command_hexes_use_opposite_back_edges(tests: Node) -> bool:
	tests._log("test_pure_state_command_hex_rules: centered opposite back edges")
	var state := {
		"hex_radius": 5,
		"groups": [
			{"name": "terran", "units": [_make_unit(1, Vector2i(4, 0))]},
			{"name": "zerg", "units": [_make_unit(2, Vector2i(-4, 0))]},
		]
	}
	var command_hexes := PureStateCommandHexRules.ensure_command_hexes(state, "terran", "zerg")
	if command_hexes.get("terran", []) != [5, 0]:
		tests._fail("Terran should own the centered +q back-edge command hex: %s" % command_hexes)
		return false
	if command_hexes.get("zerg", []) != [-5, 0]:
		tests._fail("Zerg should own the centered -q back-edge command hex: %s" % command_hexes)
		return false
	tests._pass("command hexes are centered on opposite back edges using the state hex radius")
	return true


static func _test_command_hexes_follow_rotated_deployment(tests: Node) -> bool:
	tests._log("test_pure_state_command_hex_rules: rotated deployments rotate command edges")
	var vertical := {
		"hex_radius": 5,
		"groups": [
			{"name": "terran", "units": [_make_unit(1, Vector2i(0, 4))]},
			{"name": "zerg", "units": [_make_unit(2, Vector2i(0, -4))]},
		]
	}
	var vertical_hexes := PureStateCommandHexRules.ensure_command_hexes(vertical, "terran", "zerg")
	if vertical_hexes.get("terran", []) != [0, 5] or vertical_hexes.get("zerg", []) != [0, -5]:
		tests._fail("r-axis deployment should use opposite r-axis back edges: %s" % vertical_hexes)
		return false

	var diagonal := {
		"hex_radius": 5,
		"groups": [
			{"name": "terran", "units": [_make_unit(3, Vector2i(-4, 4))]},
			{"name": "zerg", "units": [_make_unit(4, Vector2i(4, -4))]},
		]
	}
	var diagonal_hexes := PureStateCommandHexRules.ensure_command_hexes(diagonal, "terran", "zerg")
	if diagonal_hexes.get("terran", []) != [-5, 5] or diagonal_hexes.get("zerg", []) != [5, -5]:
		tests._fail("diagonal deployment should use opposite diagonal back edges: %s" % diagonal_hexes)
		return false
	tests._pass("command objectives follow the deployment axis across rotated hex scenarios")
	return true


static func _test_capture_requires_one_complete_turn_and_same_unit(tests: Node) -> bool:
	tests._log("test_pure_state_command_hex_rules: full-turn hold and relay rejection")
	var command_hexes := {
		"terran": [5, 0],
		"zerg": [-5, 0],
	}
	var before_entry := {
		"hex_radius": 5,
		"command_hexes": command_hexes.duplicate(true),
		"groups": [
			{"name": "terran", "units": [_make_unit(1, Vector2i(-4, 0)), _make_unit(3, Vector2i(-3, 0))]},
			{"name": "zerg", "units": [_make_unit(2, Vector2i(3, 0))]},
		]
	}
	var previous := PureStateCommandHexRules.initial_occupants(before_entry, "terran", "zerg", command_hexes)

	# Entering during this turn starts the hold but must not capture immediately.
	var after_entry := before_entry.duplicate(true)
	after_entry["groups"][0]["units"][0]["cell"] = [-5, 0]
	var entered := PureStateCommandHexRules.capture_after_complete_turn(
		after_entry,
		"terran",
		"zerg",
		command_hexes,
		previous
	)
	if bool((entered.get("completed", {}) as Dictionary).get("terran", false)):
		tests._fail("entering a command hex at the end of a turn must not capture immediately")
		return false

	# Remaining there through the next complete turn completes the capture.
	var held := PureStateCommandHexRules.capture_after_complete_turn(
		after_entry,
		"terran",
		"zerg",
		command_hexes,
		entered.get("occupants", {})
	)
	if not bool((held.get("completed", {}) as Dictionary).get("terran", false)):
		tests._fail("the same unit remaining on the command hex for a complete turn should capture")
		return false

	# Replacing the holder with a different unit does not satisfy the hold.
	var relay := after_entry.duplicate(true)
	relay["groups"][0]["units"][0]["cell"] = [-4, 0]
	relay["groups"][0]["units"][1]["cell"] = [-5, 0]
	var relayed := PureStateCommandHexRules.capture_after_complete_turn(
		relay,
		"terran",
		"zerg",
		command_hexes,
		entered.get("occupants", {})
	)
	if bool((relayed.get("completed", {}) as Dictionary).get("terran", false)):
		tests._fail("swapping a different unit onto the command hex must restart capture progress")
		return false
	tests._pass("capture requires the same enemy unit to hold the command hex across a full resolved turn")
	return true


static func _test_simultaneous_capture_is_a_draw(tests: Node) -> bool:
	tests._log("test_pure_state_command_hex_rules: simultaneous capture draw")
	var terran := _make_unit(1, Vector2i(-5, 0))
	var zerg := _make_unit(2, Vector2i(5, 0))
	# Active stun forces both sides to hold position for the resolved turn while
	# still exercising the normal GameplayAI -> simulator rollout pipeline.
	terran["effects"] = [{"kind": "Stun", "duration": 1, "params": {}, "pending_first_tick": false}]
	zerg["effects"] = [{"kind": "Stun", "duration": 1, "params": {}, "pending_first_tick": false}]
	var state := {
		"scenario_id": "simultaneous_command_capture",
		"hex_radius": 5,
		"command_hexes": {
			"terran": [5, 0],
			"zerg": [-5, 0],
		},
		"groups": [
			{"name": "terran", "resources": {}, "units": [terran]},
			{"name": "zerg", "resources": {}, "units": [zerg]},
		],
		"tile_resources": {},
	}
	var result := PureStateGameRollout.play_game(state, "terran", "zerg", 1, 8, 1, 1)
	if not bool(result.get("valid", false)):
		tests._fail("simultaneous command capture rollout should be valid: %s" % result)
		return false
	if str(result.get("status", "")) != "terminal":
		tests._fail("simultaneous capture should terminate the game: %s" % result)
		return false
	if str(result.get("winner", "not-empty")) != "":
		tests._fail("simultaneous capture must have no winner: %s" % result)
		return false
	if str(result.get("termination_reason", "")) != "simultaneous_command_hex_capture":
		tests._fail("simultaneous capture should report its explicit draw reason: %s" % result)
		return false
	if int(result.get("turns_played", 0)) != 1:
		tests._fail("both pre-positioned holders should complete capture after one full turn")
		return false
	tests._pass("simultaneous completed command-hex captures resolve as a draw")
	return true


static func _test_objective_advance_survives_proposal_pruning(tests: Node) -> bool:
	tests._log("test_pure_state_command_hex_rules: objective advance survives proposal pruning")
	var state := {
		"scenario_id": "objective_proposal_recall",
		"hex_radius": 5,
		"command_hexes": {
			"terran": [-5, 0],
			"zerg": [5, 0],
		},
		"groups": [
			{"name": "terran", "resources": {}, "units": [
				_make_unit(1, Vector2i(0, 0), "res://src/unit/definitions/scout.tres"),
			]},
			{"name": "zerg", "resources": {}, "units": [
				_make_unit(2, Vector2i(2, 0)),
			]},
		],
		"tile_resources": {},
	}
	var original := state.duplicate(true)
	var plans := PureStatePlans.get_candidate_plans(state, "terran", 2, 4, true)
	if state != original:
		tests._fail("objective-aware proposal generation must not mutate the source state")
		return false
	if plans.is_empty():
		tests._fail("objective-aware proposal generation should return candidate plans")
		return false

	var found_advance := false
	for plan_variant in plans:
		if not (plan_variant is Dictionary):
			continue
		var plan: Dictionary = plan_variant
		if int(plan.get("objective_progress", 0)) <= 0:
			continue
		for action_variant in plan.get("actions", []):
			if not (action_variant is Dictionary):
				continue
			var action: Dictionary = action_variant
			var config: Dictionary = Actions.get_action_config(str(action.get("action_key", "")))
			if str(config.get("type", "")) not in TurnExecutionCore.MOVE_TYPES:
				continue
			var destination := _cell_from_variant(action.get("end_point", [0, 0]))
			var before := HexGrid.hex_distance(0, 0, 5, 0)
			var after := HexGrid.hex_distance(destination.x, destination.y, 5, 0)
			if after < before:
				found_advance = true
				break
		if found_advance:
			break
	if not found_advance:
		tests._fail("a move toward the enemy command hex should survive a 2-action / 4-plan proposal budget: %s" % plans)
		return false
	tests._pass("command-hex progress remains available to search after bounded proposal pruning")
	return true


static func _make_unit(
	unit_id: int,
	cell: Vector2i,
	def_path: String = "res://src/unit/definitions/zergling.tres"
) -> Dictionary:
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


static func _cell_from_variant(value: Variant) -> Vector2i:
	if value is Vector2i:
		return value
	if value is Vector2:
		return Vector2i(int(value.x), int(value.y))
	if value is Array and value.size() >= 2:
		return Vector2i(int(value[0]), int(value[1]))
	return Vector2i.ZERO


static func _test_search_hold(tests: Node) -> bool:
	var state := {
		"hex_radius": 5,
		"command_hexes": {"terran": [5, 0], "zerg": [-5, 0]},
		"groups": [
			{"name": "terran", "resources": {}, "units": [_make_unit(1, Vector2i(-5, 0))]},
			{"name": "zerg", "resources": {}, "units": [_make_unit(2, Vector2i(3, 0))]},
		],
		"tile_resources": {},
	}
	var result := PureStateOneTurnSearch.search(state, "terran", {}, 2, 3)
	var best: Dictionary = result.best_evaluation_breakdown
	if best.terminal <= 0 or best.get("termination_reason") != "command_hex_capture":
		tests._fail("search should recognize a complete hold as a win: %s" % best)
		return false
	tests._pass("search recognizes a completed hold")
	return true


static func _test_elimination_on_capture(tests: Node) -> bool:
	var marine := _make_unit(1, Vector2i(-5, 0), "res://src/unit/definitions/marine.tres")
	marine.energy = 4
	var victim := _make_unit(2, Vector2i(-4, 0))
	victim.health = 1
	victim.effects = [{"kind": "Stun", "duration": 1, "params": {}, "pending_first_tick": false}]
	var state := {
		"hex_radius": 5,
		"command_hexes": {"terran": [5, 0], "zerg": [-5, 0]},
		"groups": [
			{"name": "terran", "resources": {}, "units": [marine]},
			{"name": "zerg", "resources": {}, "units": [victim]},
		],
		"tile_resources": {},
	}
	var shot := {"unit_id": 1, "action_key": "attack_short", "path": [], "end_point": [-4, 0]}
	if _compare_paths(tests, "elimination during hold", state, [shot], "terran", "elimination", false).is_empty():
		return false
	tests._pass("elimination takes precedence on the capture turn")
	return true


static func _test_paired_outcomes(tests: Node) -> bool:
	var defender := _make_unit(2, Vector2i(3, 0))
	defender.effects = [{"kind": "Stun", "duration": 1, "params": {}, "pending_first_tick": false}]
	var state := {
		"hex_radius": 5,
		"command_hexes": {"terran": [5, 0], "zerg": [-5, 0]},
		"groups": [
			{"name": "terran", "resources": {}, "units": [_make_unit(1, Vector2i(-4, 0))]},
			{"name": "zerg", "resources": {}, "units": [defender]},
		],
		"tile_resources": {},
	}
	var enter := {"unit_id": 1, "action_key": "fast_move", "path": [[-5, 0]], "end_point": [-5, 0]}
	var entered := _compare_paths(tests, "entry", state, [enter], "", "", false)
	if entered.is_empty() or entered.groups[0].units[0].cell != [-5, 0]:
		tests._fail("entry must reach the command hex")
		return false
	entered.groups[1].units[0] = defender.duplicate(true)
	if _compare_paths(tests, "hold", entered, [], "terran", "command_hex_capture", false).is_empty():
		return false
	entered.groups[0].units.append(_make_unit(3, Vector2i(-4, 0)))
	var leave := {"unit_id": 1, "action_key": "fast_move", "path": [[-4, -1]], "end_point": [-4, -1]}
	var replace := enter.duplicate(true)
	replace.unit_id = 3
	var relay := _compare_paths(tests, "replacement", entered, [leave, replace], "", "", false)
	if relay.is_empty() or relay.groups[0].units[1].cell != [-5, 0]:
		tests._fail("replacement must reach the original holder's hex")
		return false
	relay.groups[1].units[0] = defender.duplicate(true)
	if _compare_paths(tests, "new holder", relay, [], "terran", "command_hex_capture", false).is_empty():
		return false
	relay.groups[1].units[0].cell = [5, 0]
	if _compare_paths(tests, "both hold", relay, [], "", "simultaneous_command_hex_capture", true).is_empty():
		return false
	tests._pass("search, rollout and live adjudication agree across entry, hold, replacement and simultaneous capture")
	return true


class LocalSession extends ArenaPlaytestController:
	var artifacts := {}

	func _publish_session(result: Dictionary) -> void:
		artifacts = result


static func _compare_paths(
	tests: Node, label: String, state: Dictionary, actions: Array,
	winner: String, reason: String, draw: bool
) -> Dictionary:
	# Freeze Terran's orders and stun the sole defender so search sees the same joint turn.
	var search := PureStateOneTurnSearch.search(state, "zerg", {"terran": actions}, 1, 1)
	var rollout: Dictionary = PureStateGameRollout.replay_turns(state, "terran", "zerg", [{"terran": actions, "zerg": []}])
	var scores: Dictionary = search.best_evaluation_breakdown
	if draw and scores.total != 0.0:
		tests._fail("a simultaneous hold must score zero despite material imbalance")
		return {}
	for outcome in [scores, rollout]:
		if outcome.winner != winner or outcome.termination_reason != reason or outcome.draw != draw:
			tests._fail("%s search or rollout disagreed: %s" % [label, outcome])
			return {}
	# Hypothetical rollouts leave turn advancement to the match.
	var expected: Dictionary = rollout.final_state.duplicate(true)
	if reason.is_empty():
		expected.turn = int(state.get("turn", 1)) + 1
	for variant in ["handwritten", "selective_preview"]:
		if _arena_turn(tests, variant, label, state, actions, winner, reason, draw) != expected:
			tests._fail("%s %s did not publish the resolved turn" % [variant, label])
			return {}
		if reason.is_empty() and _arena_turn(tests, variant, label, state, actions, "", "turn_limit", false) != rollout.final_state:
			tests._fail("%s must preserve the unresolved position at the turn cap" % variant)
			return {}
	return expected


static func _arena_turn(
	tests: Node, variant: String, label: String, state: Dictionary, actions: Array,
	winner: String, reason: String, draw: bool
) -> Dictionary:
	var limit := 1 if reason == "turn_limit" else 12
	var parent := Node.new()
	var units := UnitsContainer.new()
	var session := LocalSession.new()
	parent.add_child(session)
	units.ai_group_names.append("zerg")
	var scenario := {
		"arena_playtest": {"enabled": true, "initial_state": state, "max_turns": limit, "ai_variant": variant, "budget_ms": 100},
		"groups": [{"name": "terran"}, {"name": "zerg", "ai": true}],
	}
	units.opening = MatchOpening.new(scenario)
	units.match_session = MatchSession.new(units.opening.state(), units.opening.match_id, units.opening.instance_id, limit)
	var commits := []
	var capture := {}
	var diagnostics := {}
	if session.setup(scenario, units, null):
		session.turn_committed.connect(func(result, after): commits.append([result, after]))
		EventBus.planning_started.emit()
		EventBus.planning_complete.emit()
		if units.offline_match != null and not units.offline_match.commit():
			tests._fail("preview could not lock the forced empty orders")
			units.free()
			parent.free()
			return {}
		var result := units.match_session.submit({"terran": actions, "zerg": []})
		capture = result.capture
		units.turn_committed.emit(result)
		units.turn_committed.emit(result)
		if commits.size() != 1 or not session.artifacts.is_empty():
			tests._fail("%s must record one commit before presenting the verdict" % label)
			units.free()
			parent.free()
			return {}
		if units.offline_match != null:
			diagnostics = units.offline_match.diagnostics()
			units.offline_match.present(result)
		units.turn_presented.emit()
		units.turn_presented.emit()
		EventBus.turn_changed.emit(2)
	var artifacts := session.artifacts
	parent.free()
	units.free()
	if commits.size() != 1 or artifacts.is_empty() != reason.is_empty():
		tests._fail("%s must commit once and publish only a finished session" % label)
		return {}
	var decision: Dictionary = commits[0][0]
	var after: Dictionary = commits[0][1]
	var outcomes := [decision]
	if not artifacts.is_empty():
		var record: Dictionary = artifacts.trace.turns[0]
		if record.submitted_actions != {"terran": actions, "zerg": []} or record.state_after != after or record.get("outcome") != decision:
			tests._fail("%s lost the submitted orders or committed verdict" % label)
			return {}
		if record.command_hex_capture_completed != capture.completed or record.command_hex_occupants_after != capture.occupants:
			tests._fail("%s lost capture progress" % label)
			return {}
		if record.ai_variant != variant or record.ai_settings.is_empty() or (variant == "selective_preview" and record.ai_diagnostics != diagnostics):
			tests._fail("%s lost decision metadata" % label)
			return {}
		outcomes.append_array([artifacts.manifest, artifacts.trace])
	for outcome in outcomes:
		if outcome.winner != winner or outcome.termination_reason != reason or outcome.draw != draw:
			tests._fail("%s disagreed: %s" % [label, outcome])
			return {}
	return after


static func _test_partial_elimination(tests: Node) -> bool:
	var before := {
		"observer_group": "terran",
		"command_hexes": {"terran": [5, 0], "zerg": [-5, 0]},
		"groups": [
			{"name": "terran", "units": [_make_unit(1, Vector2i.ZERO)]},
			{"name": "zerg", "units": [_make_unit(2, Vector2i.RIGHT)]},
		],
	}
	var after := before.duplicate(true)
	after.groups[1].units.clear()
	if not PureStateCommandHexRules.elimination_outcome(after, "terran", "zerg").is_empty():
		tests._fail("An observer cannot confirm the last enemy died")
		return false
	after.groups[0].units.clear()
	var observed: Dictionary = PureStateCommandHexRules.adjudicate_turn(before, after).outcome
	if observed.draw or observed.winner != "" or observed.termination_reason != "":
		tests._fail("An observer cannot infer a draw when unseen enemies could survive")
		return false
	before.erase("observer_group")
	after.erase("observer_group")
	if not PureStateCommandHexRules.adjudicate_turn(before, after).outcome.draw:
		tests._fail("The authority must confirm mutual elimination")
		return false
	tests._pass("Only authority can confirm elimination of an unseen side")
	return true
