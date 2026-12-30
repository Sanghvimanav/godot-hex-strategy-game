extends Node
## One local seat per battle. Pending orders stay off the live board until Execute.

signal turn_resolved(turn: int, state: Dictionary, actions: Dictionary, decision: Dictionary, outcome: Dictionary)

var outcome := {}
var _units: UnitsContainer
var _planner := preload("res://src/battle/ai/interruptible_planner.gd").new()
var _settings: Dictionary
var _budget_ms: int
var _decision := {}
var _planned_turn := 0
var _committed_turn := 0
var _ai: String
var _human: String
var _arena: bool


func setup(units: UnitsContainer, settings := PureStateArenaSuite.agent_settings("balanced"), budget_ms := 500, arena := false) -> void:
	_arena = arena
	_settings = settings
	_budget_ms = budget_ms
	_units = units
	_ai = units.ai_group_names[0]
	_human = units.multiplayer_my_group
	EventBus.planning_started.connect(_on_planning_started)


func _on_planning_started() -> void:
	if not outcome.is_empty() or _units.match_session.closed or _units.match_session.turn_number() <= _planned_turn:
		return
	_planned_turn = _units.match_session.turn_number()
	var world := _units.match_session.state()
	_planner.start(world, _units.opening.instance_id, _planned_turn, _ai, _human, _settings, _budget_ms)


func _exit_tree() -> void:
	_planner.cancel()


func planning_finished() -> bool:
	return _planner.is_finished()


func commit() -> bool:
	if not outcome.is_empty() or _committed_turn == _planned_turn or _planned_turn != _units.match_session.turn_number():
		return false
	_decision = _planner.commit(_units.opening.instance_id, _planned_turn)
	if _decision.is_empty():
		return false
	if not _decision.get("valid", false) or not _apply_orders(_decision.get("actions", [])):
		if _commit_rest():
			_committed_turn = _planned_turn
			return true
		outcome = {"winner": "", "termination_reason": "invalid_plan"}
		push_error("Offline opponent produced an invalid plan")
		get_parent().get_node("turn_ui").show_offline_result(outcome)
		return false
	_committed_turn = _planned_turn
	return true


# A splash footprint can extend beyond the live board even when its pure
# target is in range. Replace the entire set and discard the rejected scores.
func _commit_rest() -> bool:
	var actions := _planner.rest_orders(_decision.observation, _ai)
	if not _apply_orders(actions):
		return false
	_decision.merge({
		"valid": true, "actions": actions, "fallback": "live_options",
		"diagnostics": {}, "completed_stage": 0,
	}, true)
	return true


func _apply_orders(actions: Array) -> bool:
	var remaining := {}
	for unit in _units.get_active_units():
		if unit.get_parent().name == _ai and not _units._is_forced_no_action(unit):
			remaining[unit.get_meta("unit_id")] = unit
	var orders := {}
	for action in actions:
		var unit: Unit = remaining.get(action.unit_id)
		if unit == null:
			return false
		remaining.erase(action.unit_id)
		for option in unit.abilities_db.get_options_for_action_key(action.action_key):
			var order := _units.serialize_order(unit, option.ac)
			# For attacks the scene path is a derived animation footprint.
			# Pure orders carry a path only for movement.
			if Actions.get_action_type(order.action_key) not in TurnExecutionCore.MOVE_TYPES:
				order.path = []
			if order == action:
				orders[unit] = option
				break
		if not orders.has(unit):
			return false
	if not remaining.is_empty():
		return false
	for unit in orders:
		_units._store_planned_action(unit, orders[unit].ac, orders[unit].is_move)
	return true


func committed_decision() -> Dictionary:
	return _decision.duplicate(true)


func diagnostics() -> Dictionary:
	return _decision.get("diagnostics", {})


func present(result: TurnResult) -> void:
	_planner.deliver_feedback(_decision, {"recording": {"died_ids": result.eliminated_ids()}})
	if result.outcome.status != "playing":
		outcome = result.outcome.duplicate(true)
	turn_resolved.emit(result.resolved_turn, result.final_state, result.orders, _decision, outcome)
	if not _arena and not outcome.is_empty():
		get_parent().get_node("turn_ui").show_offline_result(outcome)
