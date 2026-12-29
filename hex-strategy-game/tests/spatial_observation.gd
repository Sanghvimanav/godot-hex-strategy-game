extends Node
## Walk out of sight by either of two legal routes, then vary the hidden order.
const Tactical = preload("res://tools/tactical_six.gd")
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")


func _ready() -> void:
	var result := {}
	for index in 2:
		var side: String = ["terran", "zerg"][index]
		result[side] = [_case(index, [3, 0]), _case(index, [2, 1])]
	var file := FileAccess.open(OS.get_cmdline_user_args()[0], FileAccess.WRITE)
	file.store_string(JSON.stringify(result))
	file.close()
	get_tree().quit()


func _sample(view: Dictionary) -> Dictionary:
	return {"state": view, "inputs": Inputs.from_view(view), "turn": view.turn_number}


func _case(index: int, target: Array) -> Dictionary:
	var world := Tactical.opening(1)
	for group in world.groups:
		group.units.resize(1)
	var side: String = world.groups[index].name
	var other: String = world.groups[1-index].name
	world.groups[index].units[0].cell = [0, 0]
	var enemy: Dictionary = world.groups[1-index].units[0]
	enemy.cell = [2, 0]
	var moves := PureStateLegalActions.get_legal_actions(world, enemy.unit_id)
	var step: Array = moves.filter(func(a): return a.path and a.end_point == target)
	if step.size() != 1:
		return {}
	var first := {side: [], other: step}
	var next: Dictionary = PureStateSimulator.simulate_turn(world, first).next_state
	var destination := [4, 0] if target == [3, 0] else [2, 2]
	var submitted := PureStateLegalActions.get_legal_actions(next, enemy.unit_id).filter(
		func(a): return a.path and a.end_point == destination)
	if submitted.size() != 1:
		return {}
	var settings := {"hidden_memory": true, "exploration_seed": 37, "own_max_plans": 3,
		"opponent_max_plans": 2, "fixed_other_group_actions": {other: submitted}}
	var planner := GameplayAI.new()
	planner.observe(world, "match", 1, side, settings)
	var live := planner.plan_turn(next, "match", 2, side, other, settings)
	var replay := PureStateGameRollout.replay_turns(world, "terran", "zerg",
		[first, {side: live.actions, other: submitted}])
	var auditor := GameplayAI.new()
	var view: Dictionary
	for turn in replay.history:
		view = auditor.observe(turn.state_before, "match", turn.turn, side, settings)
	return {"enemy": next.groups[1-index].units[0].cell, "submitted": submitted,
		"decision": [live.actions, live.diagnostics.simulations_run],
		"live": _sample(live.observation), "replay": _sample(view),
		"reset": _sample(planner.observe(next, "fresh", 1, side, settings))}
