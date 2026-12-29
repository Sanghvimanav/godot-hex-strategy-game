extends RefCounted
## Conditional turn bounds for the tactical six. See docs/ai/spatial-timing.md.
const UNKNOWN := -2
const IMPOSSIBLE := -1
const NAMES := [
	"actor_arrival", "actor_hold", "actor_ready", "actor_attack", "actor_intercept",
	"enemy_arrival", "enemy_hold", "enemy_ready", "enemy_attack", "enemy_intercept",
]


static func features(view: Dictionary, inputs: Dictionary, order: Dictionary, _team: Dictionary) -> Array:
	var side: String = view.observer_group
	var index := int(view.groups[0].name != side)
	var own: Array = view.groups[index].units
	var enemy: Dictionary = view.groups[1-index]
	var home: Array = view.command_hexes[side]
	var goal: Array = view.command_hexes[enemy.name]
	var values := []
	for unit in own:
		if unit.unit_id == order.unit_id:
			values = _times(unit, inputs.capabilities[str(unit.unit_id)].actions, goal, home, enemy.units, order)
	var earliest := [UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN]
	for unit in enemy.units:
		var times := _times(unit, inputs.capabilities[str(unit.unit_id)].actions, home, goal, own, {})
		for i in times.size():
			if earliest[i] == UNKNOWN or (times[i] >= 0 and (earliest[i] < 0 or times[i] < earliest[i])):
				earliest[i] = times[i]
	return values + earliest


static func _times(unit: Dictionary, actions: Dictionary, goal: Array, home: Array, targets: Array, order: Dictionary) -> Array:
	var cell: Array = order.end_point if order and order.path else unit.cell
	var speed := 0
	var recovery := 0
	for action in actions.values():
		if action.type.ends_with("move"):
			speed = maxi(speed, action.max_range)
		recovery = maxi(recovery, -action.get("energy_consumption", 0))
	var delay := 0
	for effect in unit.get("effects", []):
		if effect.kind == "Stun" and not effect.get("pending_first_tick", false):
			delay = maxi(delay, effect.duration)
	var elapsed := 1 if order else delay
	var gap := HexGrid.hex_distance(cell[0], cell[1], goal[0], goal[1])
	var arrival := IMPOSSIBLE
	if not gap:
		arrival = int(unit.cell != goal)
	elif speed:
		arrival = elapsed + ceili(float(gap) / speed)
	var chosen: String = order.get("action_key", "")
	var capacity: int = unit.get("max_energy", 0)
	var energy: int = unit.get("energy", 0) - actions.get(chosen, {}).get("energy_consumption", 0)
	var ready := []
	var attack := []
	var intercept := []
	var cells := [home]
	for target in targets:
		cells.append(target.cell)
	for key in actions:
		var action: Dictionary = actions[key]
		var damaging: bool = action.get("damage", 0) > 0
		if not damaging and not action.get("recharge", 0):
			continue
		var passive: bool = action.get("pattern") == "self"
		var cost: int = action.get("energy_consumption", 0) if capacity else 0
		var missing := maxi(0, cost - energy)
		var available := cost <= capacity and (not missing or recovery > 0)
		var rests := ceili(float(missing) / recovery) if missing and available else 0
		if key == chosen or passive:
			ready.append(delay + 1)
		elif available:
			ready.append(elapsed + rests + 1)
		if not damaging:
			continue
		for i in cells.size():
			var target: Array = cells[i]
			var results := intercept if i == 0 else attack
			var span := HexGrid.hex_distance(cell[0], cell[1], target[0], target[1])
			if key == chosen and order.end_point == target:
				results.append(1)
			elif passive and span == 0:
				results.append(delay + 1)
			elif available:
				var steps := maxi(0, maxi(span - action.get("max_range", 0), action.get("min_range", 0) - span))
				if steps and not speed:
					continue
				var moves := ceili(float(steps) / speed) if steps else 0
				results.append(elapsed + rests + moves + int(not passive))
	return [arrival, arrival + 1 if arrival >= 0 else arrival, ready.min() if ready else IMPOSSIBLE,
		(attack.min() if attack else IMPOSSIBLE) if targets else UNKNOWN, intercept.min() if intercept else IMPOSSIBLE]
