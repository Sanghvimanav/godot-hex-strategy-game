extends RefCounted
class_name PureStateSimulator
## Data-only simulation entry point for hypothetical turn evaluation.
##
## TurnExecutionCore mutates the supplied dictionary state while resolving a turn.
## This wrapper deep-copies both state and submitted actions first so callers can
## safely branch many candidate simulations from the same source position.

const PureStateCommandHexRules = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")


## Arena replay summaries use visibility before execution. A spotter can
## die in the same turn. Previously seen but now hidden units stay private.
static func visible_eliminations(view: Dictionary, recording: Dictionary) -> Array[int]:
	var confirmed: Array[int] = []
	var side: String = view.get("observer_group", "")
	var died: Array = recording.get("died_ids", [])
	if side.is_empty() or died.is_empty():
		return confirmed
	for group in view.groups:
		if group.name != side:
			for unit in group.units:
				if unit.unit_id in died:
					confirmed.append(unit.unit_id)
	return confirmed


## Resolves one simultaneous turn without mutating either input.
## Capture progress and outcome are derived only for two-sided command maps.
static func simulate_turn(game_state: Dictionary, player_actions: Dictionary, legacy_replay_ids := false) -> Dictionary:
	return _simulate(game_state, player_actions, null, legacy_replay_ids)


## Resolve an isolated played turn with the same rules as a hypothetical turn.
static func resolve_turn(
	game_state: Dictionary, player_actions: Dictionary,
	match_id: String, instance_id: String, resolved_turn: int
) -> TurnResult:
	var result := TurnResult.new()
	result.match_id = match_id
	result.instance_id = instance_id
	result.resolved_turn = resolved_turn
	result.starting_state = game_state.duplicate(true)
	result.orders = player_actions.duplicate(true)
	var simulation := _simulate(game_state, player_actions, result)
	result.final_state = simulation.next_state
	result.capture = simulation.capture
	result.outcome = simulation.outcome
	if not result.capture.is_empty():
		result.phases.back()["turn_outcome"] = result.final_state.get("turn_outcome", {}).duplicate(true)
	return result


static func _simulate(game_state: Dictionary, player_actions: Dictionary, result: TurnResult, legacy_replay_ids := false) -> Dictionary:
	var next_state: Dictionary = game_state.duplicate(true)
	var actions_copy: Dictionary = player_actions.duplicate(true)
	var recording: Dictionary = TurnExecutionCore.execute_turn(next_state, actions_copy, result, legacy_replay_ids)
	var hexes = game_state.get("command_hexes", {})
	var capture := {}
	if hexes is Dictionary and hexes.size() == 2:
		capture = PureStateCommandHexRules.adjudicate_turn(game_state, next_state)
		next_state.erase("turn_outcome")
		if capture.outcome.termination_reason != "":
			next_state["turn_outcome"] = capture.outcome
	return {
		"capture": capture,
		"outcome": capture.get("outcome", {}),
		"next_state": next_state,
		"recording": recording,
	}
