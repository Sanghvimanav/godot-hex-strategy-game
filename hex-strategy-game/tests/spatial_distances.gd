extends Node
const Distances = preload("res://src/battle/ai/spatial_distances.gd")
const Tactical = preload("res://tools/tactical_six.gd")
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")


func _ready() -> void:
	var cases := {}
	for index in 2:
		var side: String = ["terran", "zerg"][index]
		cases[side] = []
		for defender in [[0, -1], [0, 0], [-3, 0], [-4, 1]]:
			cases[side].append(_case(index, defender))
	var file := FileAccess.open(OS.get_cmdline_user_args()[0], FileAccess.WRITE)
	file.store_string(JSON.stringify(cases))
	file.close()
	get_tree().quit()


func _case(index: int, defender: Array) -> Dictionary:
	var world := Tactical.opening(1)
	var own: Dictionary = world.groups[index]
	var enemy: Dictionary = world.groups[1-index]
	var direction := 1 if index == 0 else -1
	own.units.resize(2)
	enemy.units.resize(1)
	own.units[0].cell = [2 * direction, -direction]
	own.units[1].cell = [direction, 0]
	enemy.units[0].cell = [defender[0] * direction, defender[1] * direction]
	var replay := PureStateGameRollout.replay_turns(world, "terran", "zerg", [{"terran": [], "zerg": []}])
	var view := GameplayAI.new().observe(replay.history[0].state_before, "distance", 1, own.name, {})
	var inputs := Inputs.from_view(view)
	var ally: Dictionary = inputs.legal_actions.filter(func(a):
		return a.unit_id == own.units[0].unit_id and a.path and a.end_point == [direction, -direction])[0]
	var live := []
	for order in inputs.legal_actions:
		live.append(Distances.features(view, inputs, order, {ally.unit_id: ally}))
	return {"view": view, "inputs": inputs, "actor": own.units[1].unit_id,
		"names": Distances.NAMES, "ally": ally, "live": live}
