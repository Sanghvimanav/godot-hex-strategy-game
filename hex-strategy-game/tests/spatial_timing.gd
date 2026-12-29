extends Node
const Tactical = preload("res://tools/tactical_six.gd")
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")
const Timing = preload("res://src/battle/ai/spatial_timing.gd")


var opening := Tactical.opening(1)


func _ready() -> void:
	var data := {"names": Timing.NAMES, "positions": [], "races": []}
	data.holds = [_hold(false, false), _hold(true, false), _hold(false, true)]
	data.recovery = _recovery()
	for distance in [0, 1]:
		for target in [2, -2]:
			data.races.append(_race(distance, target))
	for world in [opening.duplicate(true), Tactical.opening(2), _duel(1)]:
		for side in ["terran", "zerg"]:
			var view := GameplayAI.new().observe(world, "timing", 1, side, {})
			var inputs := Inputs.from_view(view)
			var live := []
			for order in inputs.legal_actions:
				live.append(Timing.features(view, inputs, order, {}))
			data.positions.append({"view": view, "inputs": inputs, "live": live})
	var file := FileAccess.open(OS.get_cmdline_user_args()[0], FileAccess.WRITE)
	file.store_string(JSON.stringify(data))
	file.close()
	get_tree().quit()


func _duel(distance: int) -> Dictionary:
	var world := opening.duplicate(true)
	world.hex_radius = 2
	world.command_hexes = {"terran": [2, 0], "zerg": [-2, 0]}
	world.groups[0].units = [world.groups[0].units[1]]
	world.groups[1].units.remove_at(0)
	world.groups[0].units[0].cell = [0, 0]
	world.groups[1].units[0].cell = [-1, 0]
	world.groups[1].units[1].cell = [2 - distance, 0]
	for group in world.groups:
		for unit in group.units:
			unit.health = 1
	return world


func _legal(world: Dictionary, id: int, key: String, q: int) -> Dictionary:
	for action in PureStateLegalActions.get_legal_actions(world, id):
		if action.action_key == key and action.end_point == [q, 0]:
			return action
	assert(false, "Expected legal order " + key)
	return {}


func _race(distance: int, target: int) -> Dictionary:
	var world := _duel(distance)
	var shot := _legal(world, 2, "attack_ray", target)
	var first := {"terran": [shot], "zerg": [_legal(world, 5, "move_short", -2),
		_legal(world, 6, "move_short" if distance else "rest_no_energy", 2)]}
	var turns := [first]
	var result := PureStateGameRollout.replay_turns(world, "terran", "zerg", turns)
	if not result.termination_reason:
		var next: Dictionary = result.history[0].state_after
		var reply := [_legal(next, 5, "attack_hydralisk", 0)] if target == 2 else [_legal(next, 6, "rest_no_energy", 2)]
		turns.append({"terran": [_legal(next, 2, "attack_ray", -target)], "zerg": reply})
		result = PureStateGameRollout.replay_turns(world, "terran", "zerg", turns)
	var view := GameplayAI.new().observe(world, "timing", 1, "terran", {})
	return {"winner": result.winner, "reason": result.termination_reason, "turns": result.turns_played,
		"live": Timing.features(view, Inputs.from_view(view), shot, {})}


func _hold(late: bool, swap: bool) -> Dictionary:
	var world := _duel(1)
	world.groups[0].units[0].cell = [-1, 0]
	var allies: Array = opening.duplicate(true).groups[0].units
	allies[0].cell = [2, 0]
	allies[2].cell = [-2, 1]
	world.groups[0].units.append_array([allies[0], allies[2]])
	world.groups[1].units[0].cell = [-2, 0]
	world.groups[1].units[1].cell = [0 if late else 1, 0]
	world.groups[1].units[1].health = 4
	var move := _legal(world, 2, "move_short", -2)
	var first := {"terran": [move], "zerg": [_legal(world, 6, "move_short", 1 if late else 2)]}
	var next: Dictionary = PureStateGameRollout.replay_turns(world, "terran", "zerg", [first]).history[0].state_after
	var second := {"terran": [_legal(next, 2, "rest_no_energy", -2)],
		"zerg": [_legal(next, 6, "move_short" if late else "rest_no_energy", 2)]}
	if swap:
		second.terran = [_legal(next, 2, "move_short", -1), _legal(next, 3, "move_short", -2)]
	var result := PureStateGameRollout.replay_turns(world, "terran", "zerg", [first, second])
	var view := GameplayAI.new().observe(world, "timing", 1, "terran", {})
	return {"winner": result.winner, "reason": result.termination_reason, "turns": result.turns_played,
		"live": Timing.features(view, Inputs.from_view(view), move, {})}


func _recovery() -> Dictionary:
	var world := opening.duplicate(true)
	world.groups[0].units[2].energy = 0
	var view := GameplayAI.new().observe(world, "timing", 1, "terran", {})
	var rest := _legal(world, 3, "reload", 2)
	var turns := [{"terran": [rest], "zerg": []}]
	var next: Dictionary = PureStateGameRollout.replay_turns(world, "terran", "zerg", turns).history[0].state_after
	var resupply := func(a): return a.action_key == "resupply_adjacent"
	return {"before": PureStateLegalActions.get_legal_actions(world, 3).any(resupply),
		"after": PureStateLegalActions.get_legal_actions(next, 3).any(resupply),
		"live": Timing.features(view, Inputs.from_view(view), rest, {})}
