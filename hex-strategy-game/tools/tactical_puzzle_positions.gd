extends RefCounted
## Synthetic midgames only. None has the 3v3 deployment geometry accepted
## by the training or independent evaluation opening catalogues.
const Tactical = preload("res://tools/tactical_six.gd")
const Planner = preload("res://src/battle/ai/interruptible_planner.gd")

# Each row supplies a Tactical unit ID, cell and remaining health.
# Optional orders replace rest by unit ID for the fixed opposing reply.
const CASES := {
	# The Scout has bypassed the screen. Hold behind it despite the duel.
	"flanking": {"units": [[1,0,0,1], [2,-6,0,1], [4,1,0,2], [6,-2,0,2]],
		"actions": {4: ["fast_move", [0,0]]}},
	# Two firing angles must hit the same target to finish it.
	"crossfire": {"units": [[1,-1,0,2], [2,2,0,2], [4,0,0,2]],
		"actions": {1: ["attack_short", [0,0]], 2: ["attack_ray", [0,0]]}},
	"interception": {"units": [[2,4,0,2], [4,6,0,1]],
		"actions": {2: ["attack_ray", [6,0]]}},
	"retreat": {"units": [[3,0,0,1], [5,2,0,2]],
		"actions": {5: ["attack_hydralisk", [0,0]]}},
	"command_race": {"units": [[1,-6,0,1], [4,6,0,1]]},
	"invisible_threat": {"units": [[1,3,0,2], [6,6,0,1]]},
	# Lose the Marine to a spine while shooting the Command occupant.
	"sacrifice": {"units": [[1,5,0,1], [2,-6,0,1], [4,6,0,1], [5,3,0,1]],
		"actions": {1: ["attack_short", [6,0]], 5: ["attack_hydralisk", [5,0]]}},
	# Split fire. Both threats die only if the Scout handles the far one.
	"coordination": {"units": [[1,0,0,2], [2,1,1,2], [4,1,0,1], [6,3,1,1]],
		"actions": {1: ["attack_short", [1,0]], 2: ["attack_ray", [3,1]]}},
	"repetition": {"units": [[2,0,0,2], [6,2,0,1]], "rests": 3},
	"three_vs_one": {"units": [[2,-6,0,1], [4,-5,0,1], [5,-4,0,1], [6,-3,0,1]],
		"actions": {4: ["fast_move", [-6,0]]}},
}


static func position(skill: String) -> Dictionary:
	var spec: Dictionary = CASES[skill]
	var world := Tactical.opening(1)
	var roster: Array = world.groups[0].units + world.groups[1].units
	for group in world.groups:
		group.units = []
	for row in spec.units:
		var unit: Dictionary = roster[row[0] - 1]
		unit.cell = [row[1], row[2]]
		unit.health = row[3]
		world.groups[0 if row[0] <= 3 else 1].units.append(unit)
	var history := []
	var orders := {}
	for step in spec.get("rests", 0) + 1:
		for group in world.groups:
			orders[group.name] = Planner.rest_orders(world, group.name)
		if step < spec.get("rests", 0):
			history.append(world)
			world = PureStateSimulator.simulate_turn(world, orders).next_state
	for id in spec.get("actions", {}):
		var wanted: Array = spec.actions[id]
		var plan: Array = orders.terran if id <= 3 else orders.zerg
		var found := false
		for option in PureStateLegalActions.get_legal_actions(world, id):
			if [option.action_key, option.end_point] == wanted:
				for index in plan.size():
					if plan[index].unit_id == id:
						plan[index] = option
						found = true
						break
				break
		if not found:
			return {}
	return {"world": world, "orders": orders, "history": history}
