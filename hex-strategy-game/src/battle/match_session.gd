class_name MatchSession
extends RefCounted
## Owns a played position. Only detached copies leave the match.

var error: String
var closed := false
var _accepted := {}
var _match_id: String
var _instance_id: String
var _max_turns: int
var _elimination: bool
var _state: Dictionary
var _history: Array[Dictionary] = []


func _init(initial_state: Dictionary, match_id: String, instance_id: String, max_turns := 0, elimination := true) -> void:
	_match_id = match_id
	_instance_id = instance_id
	_max_turns = max_turns
	_elimination = elimination
	_state = initial_state.duplicate(true)


func state() -> Dictionary:
	return _state.duplicate(true)


func turn_number() -> int:
	return int(_state.get("turn", 1))


func history() -> Array[Dictionary]:
	return _history.duplicate(true)


func accepted_orders() -> Dictionary:
	return _accepted.duplicate(true)


## Seat validation precedes submission. Nothing may replace accepted orders
## if resolution or validation fails.
func submit(orders: Dictionary, diagnostics := {}) -> TurnResult:
	if closed:
		return null
	_accepted = orders.duplicate(true)
	var turn := turn_number()
	var result := PureStateSimulator.resolve_turn(_state, _accepted, _match_id, _instance_id, turn)
	if result == null or not result.is_valid() or result.match_id != _match_id \
			or result.instance_id != _instance_id or result.resolved_turn != turn \
			or result.starting_state != _state or result.orders != _accepted:
		return _fail()

	result.outcome = _decision(result)
	if result.outcome.status == "playing":
		result.advance_turn()
	var winner: String = result.outcome.winner
	if not winner.is_empty() and not _state.groups.any(func(side): return side.name == winner):
		return _fail()
	if result.reconstruct(result.phases.size()) != result.final_state:
		return _fail()

	_state = result.final_state.duplicate(true)
	closed = result.outcome.status != "playing"
	_history.append({
		"turn": turn, "orders": _accepted, "diagnostics": diagnostics.duplicate(true),
		"capture": result.capture.duplicate(true), "outcome": result.outcome.duplicate(true),
	})
	_accepted = {}
	return result


func _fail() -> TurnResult:
	closed = true
	error = "Turn resolution failed"
	return null


func _decision(result: TurnResult) -> Dictionary:
	# Command maps already adjudicate both capture and elimination in the simulator.
	var verdict := result.outcome.duplicate()
	var groups: Array = result.final_state.groups
	if result.capture.is_empty() and _elimination and groups.size() == 2:
		verdict = PureStateCommandHexRules.elimination_outcome(result.final_state, groups[0].name, groups[1].name)
	elif result.capture.is_empty() and _elimination:
		# Multiplayer scenarios may seat more than two sides.
		var survivors := groups.filter(func(side):
			return not side.get("ai", false) and side.units.any(func(unit): return unit.health > 0)
		)
		if survivors.size() <= 1:
			verdict = {"winner": "" if survivors.is_empty() else survivors[0].name, "termination_reason": "elimination"}
	if verdict.get("termination_reason", "") != "":
		verdict.status = "terminal"
		verdict.draw = verdict.winner == ""
		return verdict
	if _max_turns > 0 and _history.size() + 1 >= _max_turns:
		return {"status": "turn_limit", "winner": "", "draw": false, "termination_reason": "turn_limit"}
	return {"status": "playing", "winner": "", "draw": false, "termination_reason": ""}
