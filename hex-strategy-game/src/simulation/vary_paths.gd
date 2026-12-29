extends RefCounted
## Offer one alternative to a contested move or a direct command advance.
## Footprints guide proposal order only. Search resolves the simultaneous turn.

const DamageFootprint = preload("res://src/simulation/damage_footprint.gd")


static func propose(state: Dictionary, side: String, best: Dictionary, choices: Dictionary,
		replies: Array, ranked: Array) -> Dictionary:
	if state.get("observer_group") != side or not best.actions.any(_moves):
		return {}
	var units := {}
	var positions := {}
	var possible := {}
	for group in state.groups:
		for unit in group.units:
			if unit.health <= 0:
				continue
			if group.name == side:
				units[unit.unit_id] = unit
				positions[unit.unit_id] = Vector2i(unit.cell[0], unit.cell[1])
			else:
				var legal := PureStateLegalActions.get_legal_actions(state, unit.unit_id)
				possible.merge(DamageFootprint.estimate(state, legal))
	for order in best.actions:
		if not units.has(order.unit_id):
			return {}
		if _moves(order):
			positions[order.unit_id] = _target(order)

	var predicted := {}
	for reply in replies:
		predicted.merge(DamageFootprint.estimate(state, reply.actions))
		for order in reply.actions:
			if _moves(order):
				predicted[_target(order)] = true
	var seen := {}
	for row in ranked:
		seen[PureStatePlans._plan_signature(row.actions)] = true

	var proposal := {}
	var priority := Vector3i.ZERO
	for index in best.actions.size():
		var original: Dictionary = best.actions[index]
		if not _moves(original):
			continue
		var unit: Dictionary = units[original.unit_id]
		var current := _target(original)
		var allies := positions.values()
		allies.erase(current)
		var crowded := allies.has(current)
		var risk := _risk(current, predicted, possible)
		var progress := PureStatePlans._objective_progress_for_action(state, side, unit, original)
		if not crowded and risk == 0 and progress <= 0:
			continue
		# The retained beam may have discarded every safe lateral move.
		var retained: Array = choices.get(unit.unit_id, [])
		var old_score := _score(state, side, unit, original, retained)
		for action in PureStateLegalActions.get_legal_actions(state, unit.unit_id):
			var moving := _moves(action)
			var target := _target(action) if moving else Vector2i(unit.cell[0], unit.cell[1])
			if target == current or target in allies:
				continue
			var reduction := risk - _risk(target, predicted, possible)
			if reduction < 0:
				continue
			var advance := PureStatePlans._objective_progress_for_action(state, side, unit, action)
			var kind := 1
			if moving:
				if reduction == 0 and not crowded and (progress <= 0 or advance < 0 or advance >= progress):
					continue
				kind = 2
			elif action.action_key not in PureStatePlans.REST_ACTION_KEYS:
				if Actions.get_action_config(action.action_key).get("damage", 0) <= 0:
					continue
				if PureStatePlans._count_units_in_cells(state, side, [_target(action)], true) == 0:
					continue
				kind = 3
			elif reduction == 0 and not crowded and progress <= 0:
				continue
			# Break ties by preferring a shot, then a sidestep, then waiting.
			var candidate := Vector3i(reduction + int(crowded), kind, advance)
			if candidate <= priority:
				continue
			var edited: Array = best.actions.duplicate()
			edited[index] = action
			if seen.has(PureStatePlans._plan_signature(edited)):
				continue
			priority = candidate
			proposal = {
				"actions": edited,
				"intent": PureStatePlanIntents.classify_plan(state, side, edited),
				"proposal_score": best.proposal_score - old_score + _score(state, side, unit, action, retained),
			}
	return proposal


static func _risk(cell: Vector2i, predicted: Dictionary, possible: Dictionary) -> int:
	return 2 if predicted.has(cell) else int(possible.has(cell))


static func _score(state: Dictionary, side: String, unit: Dictionary, action: Dictionary, retained: Array) -> float:
	for choice in retained:
		if choice.action == action:
			return choice.score
	var advance := PureStatePlans._objective_progress_for_action(state, side, unit, action)
	var bonus := maxi(0, advance) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT
	return PureStatePlans._score_action(state, side, unit, action) + bonus


static func _moves(action: Dictionary) -> bool:
	return Actions.get_action_config(action.action_key).get("type") in TurnExecutionCore.MOVE_TYPES


static func _target(action: Dictionary) -> Vector2i:
	return Vector2i(action.end_point[0], action.end_point[1])
