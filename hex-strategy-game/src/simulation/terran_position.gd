extends RefCounted
## Try one legal sidestep or advance from the incumbent. The reply footprints
## are hints only. The search still resolves movement, timing and passive fire.

const DamageFootprint = preload("res://src/simulation/damage_footprint.gd")


static func propose(state: Dictionary, best: Dictionary, choices: Dictionary,
		replies: Array, ranked: Array) -> Dictionary:
	if state.get("observer_group") != "terran":
		return {}
	var positions := {}
	for group in state.groups:
		if group.name == "terran":
			for unit in group.units:
				if unit.health > 0:
					positions[unit.unit_id] = Vector2i(unit.cell[0], unit.cell[1])
	for order in best.actions:
		if not positions.has(order.unit_id):
			return {}
		if _moves(order):
			positions[order.unit_id] = _destination(order)

	var unsafe := {}
	for reply in replies:
		unsafe.merge(DamageFootprint.estimate(state, reply.actions))
		for action in reply.actions:
			if _moves(action):
				unsafe[_destination(action)] = true

	var seen := {}
	for row in ranked:
		seen[PureStatePlans._plan_signature(row.actions)] = true
	var proposal := {}
	var best_priority := Vector2i.ZERO
	var objective := PureStatePlans._enemy_command_hex(state, "terran")
	for index in best.actions.size():
		var order: Dictionary = best.actions[index]
		if not _moves(order):
			continue
		var current: Vector2i = positions[order.unit_id]
		var allies := positions.values()
		allies.erase(current)
		var exposed := unsafe.has(current) or allies.has(current)
		var options: Array = choices.get(order.unit_id, [])
		for choice in options:
			if not _moves(choice.action):
				continue
			var target := _destination(choice.action)
			if target == current or unsafe.has(target) or allies.has(target):
				continue
			var gain := 0
			if objective.has("cell"):
				gain = _distance(current, objective.cell) - _distance(target, objective.cell)
			# First resolve a threatened or crowded destination, then prefer
			# progress. Ties retain the beam's stable unit and choice order.
			var priority := Vector2i(int(exposed), gain)
			if priority <= best_priority:
				continue
			var edited: Array = best.actions.duplicate()
			edited[index] = choice.action
			if seen.has(PureStatePlans._plan_signature(edited)):
				continue
			best_priority = priority
			proposal = {
				"actions": edited,
				"intent": PureStatePlanIntents.classify_plan(state, "terran", edited),
				"proposal_score": best.proposal_score + choice.score - _score(options, order),
			}
	return proposal


static func _score(options: Array, action: Dictionary) -> float:
	for choice in options:
		if choice.action == action:
			return choice.score
	return 0.0


static func _moves(action: Dictionary) -> bool:
	return Actions.get_action_config(action.action_key).get("type") in TurnExecutionCore.MOVE_TYPES


static func _destination(action: Dictionary) -> Vector2i:
	return Vector2i(action.end_point[0], action.end_point[1])


static func _distance(a: Vector2i, b: Vector2i) -> int:
	return HexGrid.hex_distance(a.x, a.y, b.x, b.y)
