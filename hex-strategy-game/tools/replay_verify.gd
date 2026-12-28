extends Node
## Replay the submitted orders independently of all policy decisions.

const LocalOpponent = preload("res://src/battle/ai/local_opponent.gd")
const Planner = preload("res://src/battle/ai/interruptible_planner.gd")

func _ready() -> void:
	var definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	if definitions.is_empty():
		get_tree().quit(1)
		return
	var allowed := {}
	for definition in definitions:
		allowed[definition.resource_path] = true
	var args := OS.get_cmdline_user_args()
	var paths = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	for index in paths.size():
		var path: String = paths[index]
		var raw = JSON.parse_string(FileAccess.get_file_as_string(path))
		var trace: Dictionary = preload("res://src/battle/mistake_report.gd")._restore(raw) if raw is Dictionary else {}
		var report := _verify(trace) if _readable(trace, allowed) else {
			"state": "unverifiable", "orders": "unverifiable", "observation": "unverifiable",
			"budget": "unverifiable", "first": {"turn": 0, "seat": "joint", "reason": "invalid_trace"},
		}
		if args[1] != "-":
			report.comparison = _compare(trace, args[1]) if report.state == "pass" else {"status": "error"}
		report["match"] = index + 1
		print("REPLAY ", JSON.stringify(report))
	get_tree().quit()


# Never pass arbitrary resource paths from a recording to the simulator.
func _readable(trace: Dictionary, allowed: Dictionary) -> bool:
	if not trace.has_all(["game_id", "human_group", "ai_group", "status", "winner", "termination_reason"]) \
			or not trace.get("source") is Dictionary or not trace.get("turns") is Array \
			or not trace.get("final_state") is Dictionary:
		return false
	for turn in trace.turns:
		if not turn is Dictionary or not turn.get("state_before") is Dictionary or not turn.get("state_after") is Dictionary \
				or not turn.get("human_actions") is Array or not turn.get("ai_actions") is Array:
			return false
		var groups = turn.state_before.get("groups")
		if not groups is Array or groups.size() != 2:
			return false
		var sides := [trace.human_group, trace.ai_group]
		for group in groups:
			if not group is Dictionary or group.get("name") not in sides or not group.get("units") is Array:
				return false
			sides.erase(group.name)
			for unit in group.units:
				if not unit is Dictionary or not allowed.has(unit.get("def_path")):
					return false
	return true


func _mark(report: Dictionary, field: String, turn: int, seat: String, reason: String, verdict := "fail") -> void:
	if report[field] != "fail":
		report[field] = verdict
	if reason not in report.reasons:
		report.reasons.append(reason)
	if report.first.is_empty() or turn < report.first.turn:
		report.first = {"turn": turn, "seat": seat, "reason": reason}


func _verify(trace: Dictionary) -> Dictionary:
	var report := {"first": {}, "reasons": [], "state": "pass", "orders": "pass", "observation": "pass",
		"confirmed_losses": 0, "budget": "pass", "root": 0, "refinement": 0}
	var ai: String = trace.ai_group
	var human: String = trace.human_group
	if trace.get("trace_schema_version") != 1 or trace.get("turns_played") != trace.turns.size() \
			or trace.turns.is_empty() or ai == human or trace.get("groups") != [human, ai]:
		_mark(report, "state", trace.turns.size() + 1, "joint", "incomplete_recording")
		if trace.turns.is_empty():
			for field in ["orders", "observation", "budget"]:
				report[field] = "unverifiable"
			return report
	var seat := GameplayAI.new()
	var source: Dictionary = trace.source
	var revision := ArenaPlaytestData.policy_revision()
	var state: Dictionary = trace.turns[0].state_before
	var cap: int = source.get("max_turns", 0)
	if cap <= 0 and source.get("base_scenario_id") in PureStateArenaSuite.FAMILY_MAX_TURNS:
		cap = PureStateArenaSuite.FAMILY_MAX_TURNS[source.base_scenario_id] + PureStateArenaSuite.ARENA_TURN_ALLOWANCE
	for index in trace.turns.size():
		var turn: Dictionary = trace.turns[index]
		var number: int = index + 1
		if turn.get("turn") != number or not turn.has("submitted_actions"):
			_mark(report, "state", number, "joint", "turn")
		var view := seat.observe(state, trace.game_id, number, ai)
		var plan := {}
		if revision.is_empty() or source.get("policy_revision") != revision \
				or source.get("godot_version", {}).get("string") != Engine.get_version_info().string:
			_mark(report, "orders", number, ai, "revision", "unverifiable")
		else:
			plan = _reproduce(view, ai, human, source, turn)
			if not plan.get("valid", false):
				_mark(report, "orders", number, ai, "profile_or_stage", "unverifiable")
			elif not _same(plan.actions, turn.ai_actions):
				_mark(report, "orders", number, ai, "orders")
		var submitted: Dictionary = turn.get("submitted_actions", {})
		if submitted.size() != 2 or not submitted.has_all([ai, human]):
			_mark(report, "state", number, "joint", "submission")
		if not _same(_normalize(submitted.get(ai, [])), _normalize(turn.ai_actions)):
			_mark(report, "orders", number, ai, "submitted_orders")
		if not _same(submitted.get(human), turn.human_actions) or not _legal(state, human, _normalize(turn.human_actions)):
			_mark(report, "observation", number, human, "illegal")
		if not _legal(view, ai, _normalize(turn.ai_actions)):
			_mark(report, "observation", number, ai, "illegal")
		_budget(report, number, ai, source, turn, plan)
		var replay := PureStateReplayV1.build(state, [turn])
		var check := PureStateReplayV1.verify(replay)
		if not check.verified or not _same(state, turn.state_before):
			_mark(report, "state", number, "joint", "board")
			break
		state = check.final_state
		var deaths := []
		for event in replay.turns[0].resolution_events:
			if event.code == "unit_eliminated":
				deaths.append(event.unit_id)
		var evidence := ArenaPlaytestData.observation_evidence(view, deaths)
		report.confirmed_losses += evidence.confirmed.size()
		if turn.has("ai_observation") and not _same(evidence, turn.ai_observation):
			_mark(report, "observation", number, ai, "observation_or_feedback")
		elif not turn.has("ai_observation") and plan.get("valid", false):
			_mark(report, "observation", number, ai, "missing_observation", "unverifiable")
		var last: bool = number == trace.turns.size()
		var outcome := ArenaPlaytestController.match_decision(state, number, cap)
		if not _board_matches(state, turn.state_after, last) or (last and not _board_matches(state, trace.final_state, true)):
			_mark(report, "state", number, "joint", "board")
		if cap <= 0 and not state.has("turn_outcome"):
			_mark(report, "state", number, "joint", "turn_limit", "unverifiable")
		elif not last and outcome.status != "playing":
			_mark(report, "state", number, "joint", "after_result")
		elif last and (outcome.status == "playing" or outcome.status != trace.status or outcome.winner != trace.winner \
				or outcome.termination_reason != trace.termination_reason \
				or outcome.draw != trace.get("draw", trace.status == "terminal" and trace.winner == "")):
			_mark(report, "state", number, "joint", "result")
	return report


func _board_matches(state: Dictionary, recorded: Dictionary, last: bool) -> bool:
	# Older traces carry the final verdict at match level only.
	var board := state.duplicate()
	if last and not recorded.has("turn_outcome"):
		board.erase("turn_outcome")
	return _same(board, recorded)


func _same(actual: Variant, recorded: Variant) -> bool:
	return JSON.stringify(actual) == JSON.stringify(recorded)


func _legal(view: Dictionary, side: String, orders: Array) -> bool:
	var available := {}
	for group in view.groups:
		if group.name == side:
			for unit in group.units:
				available[int(unit.unit_id)] = true
	for action in orders:
		var id := int(action.unit_id)
		if not available.erase(id) or not _same_legal(view, id, action):
			return false
	return true


func _same_legal(view: Dictionary, id: int, order: Dictionary) -> bool:
	for option in PureStateLegalActions.get_legal_actions(view, id):
		if _same(option, order):
			return true
	return false


func _reproduce(view: Dictionary, ai: String, human: String, source: Dictionary, turn: Dictionary) -> Dictionary:
	var settings := PureStateArenaSuite.agent_settings(source.get("ai_agent_profile", ""))
	if settings.is_empty() or source.get("ai_group") != ai or source.get("human_group") != human \
			or turn.get("ai_variant") != source.get("ai_variant") or source.get("ai_evaluator") != "handwritten":
		return {}
	if source.ai_variant == ArenaPlaytestScenario.AI_VARIANT_PREVIEW:
		if source.ai_agent_profile != "balanced" or not turn.has("fallback"):
			return {}
		settings = LocalOpponent.settings(true)
		match turn.get("completed_stage"):
			0:
				if turn.fallback != "rest" or not _same(settings, turn.get("ai_settings")):
					return {}
				return {"valid": true, "actions": Planner.rest_orders(view, ai), "rest": true}
			1:
				settings.own_max_plans = 2
				settings.opponent_max_plans = 2
			2:
				pass
			_:
				return {}
		if turn.fallback != "":
			return {}
	elif source.ai_variant != "handwritten" or turn.has("completed_stage") or turn.has("fallback"):
		return {}
	if turn.get("ai_policy") != settings.policy or turn.get("ai_evaluator") != settings.evaluator \
			or not _same(settings, turn.get("ai_settings")):
		return {}
	return GameplayAI.choose_actions(view, ai, human, settings)


func _budget(report: Dictionary, number: int, ai: String, source: Dictionary, turn: Dictionary, plan: Dictionary) -> void:
	var diagnostics: Dictionary = turn.get("ai_diagnostics", {})
	if source.get("ai_variant") == ArenaPlaytestScenario.AI_VARIANT_PREVIEW:
		if not turn.has_all(["budget_ms", "elapsed_usec", "completed_usec", "early_submit"]) or not source.has("budget_ms"):
			_mark(report, "budget", number, ai, "timing_or_work", "unverifiable")
		elif turn.budget_ms not in LocalOpponent.BUDGETS or source.budget_ms != turn.budget_ms \
				or turn.completed_usec < 0 or turn.completed_usec > turn.budget_ms * 1000 \
				or turn.elapsed_usec < turn.completed_usec or turn.early_submit != (turn.elapsed_usec < turn.budget_ms * 1000) \
				or diagnostics.get("elapsed_ms", 0) * 1000 > turn.completed_usec + 1:
			_mark(report, "budget", number, ai, "deadline")
		if plan.get("rest", false):
			if not diagnostics.is_empty():
				_mark(report, "budget", number, ai, "fallback_work")
			return
	elif source.get("budget_ms") != 0 or turn.has("budget_ms"):
		_mark(report, "budget", number, ai, "unknown_limits", "unverifiable")
	if not diagnostics.has("elapsed_ms") or not diagnostics.has("simulations_run"):
		_mark(report, "budget", number, ai, "timing_or_work", "unverifiable")
		return
	if not plan.get("valid", false):
		_mark(report, "budget", number, ai, "unknown_limits", "unverifiable")
		return
	var total: int = plan.diagnostics.simulations_run
	var extra: int = plan.diagnostics.selective_depth.get("continued", 0)
	var root := total - extra
	report.root += root
	report.refinement += extra
	if diagnostics.elapsed_ms < 0 or diagnostics.simulations_run != total \
			or diagnostics.get("selective_depth", {}).get("continued", 0) != extra \
			or (plan.settings.selective_depth and (total > 32 or not diagnostics.get("selective_depth", {}).has("continued"))) \
			or root > plan.settings.own_max_plans * plan.settings.opponent_max_plans:
		_mark(report, "budget", number, ai, "work_or_time")


func _compare(trace: Dictionary, profile: String) -> Dictionary:
	var result := {"diverged": 0, "turn": 0, "status": "error"}
	var settings := PureStateArenaSuite.agent_settings(profile)
	if settings.is_empty():
		return result
	var seat := GameplayAI.new()
	var ai: String = trace.ai_group
	var human: String = trace.human_group
	var state: Dictionary = trace.turns[0].state_before
	for turn in trace.turns:
		result.turn += 1
		var plan := seat.plan_turn(state, trace.game_id, result.turn, ai, human, settings)
		if not plan.valid or not _legal(plan.observation, ai, plan.actions):
			return result
		var orders := _normalize(turn.human_actions)
		if not _legal(state, human, orders):
			result.status = "incompatible"
			return result
		if result.diverged == 0 and not _same(plan.actions, turn.ai_actions):
			result.diverged = result.turn
		state = PureStateGameRollout.resolve_joint_turn(state, human, orders, ai, plan.actions).next_state
		if state.has("turn_outcome"):
			result.status = "terminal"
			return result
	result.status = "recording_end"
	return result


# Live attack paths contain display cells. Only movement paths encode orders.
func _normalize(actions: Array) -> Array:
	var orders := actions.duplicate(true)
	for order in orders:
		if Actions.get_action_type(order.action_key) not in TurnExecutionCore.MOVE_TYPES:
			order.path = []
	return orders
