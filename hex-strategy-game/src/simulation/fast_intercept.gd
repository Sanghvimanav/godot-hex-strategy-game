extends RefCounted
## A fast passive lands before ordinary movement. Offer one pursuit of a
## visible, vulnerable target without predicting a normal mover's destination.
const Footprint = preload("res://src/simulation/damage_footprint.gd")


static func _priority(state: Dictionary, side: String, unit: Dictionary, order: Dictionary) -> float:
	if order.action_key != "fast_move" or "attack_passive" not in TurnExecutionCore.get_unit_def(unit.def_path).passive_action_keys:
		return 0.0
	var score := 0.0
	for group in state.groups:
		if group.name == side:
			continue
		for target in group.units:
			var definition := TurnExecutionCore.get_unit_def(target.def_path)
			if target.health > 2 or "fast_move" in definition.move_action_keys:
				continue
			var distance := _distance(target.cell, order.end_point)
			if distance >= _distance(target.cell, unit.cell):
				continue
			if distance == 0:
				score = maxf(score, 24.0 if target.health == 1 else 12.0)
			elif distance == 1 and definition.passive_action_keys.is_empty():
				score = maxf(score, 16.0 if target.health == 1 else 8.0)
	return score


static func _distance(a: Array, b: Array) -> int:
	return HexGrid.hex_distance(a[0], a[1], b[0], b[1])


static func revise(state: Dictionary, side: String, candidates: Array, replies: Array) -> Array:
	if candidates.size() < 3:
		return candidates
	var best: Dictionary = candidates.front()
	var danger := {}
	for reply in replies:
		danger.merge(Footprint.estimate(state, reply.actions))
	var replacement := {}
	var priority := 0.0
	for index in best.actions.size():
		var old: Dictionary = best.actions[index]
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		if "attack_passive" not in TurnExecutionCore.get_unit_def(unit.def_path).passive_action_keys:
			continue
		var old_value := _priority(state, side, unit, old)
		for move in PureStateLegalActions.get_legal_actions(state, unit.unit_id):
			var value := _priority(state, side, unit, move)
			if value <= old_value or value <= priority:
				continue
			if danger.has(Vector2i(move.end_point[0], move.end_point[1])) and value < 24.0:
				continue
			var orders: Array = best.actions.duplicate()
			orders[index] = move
			if candidates.any(func(row): return row.actions == orders):
				continue
			priority = value
			replacement = {
				"actions": orders,
				"intent": PureStatePlanIntents.classify_plan(state, side, orders),
				"proposal_score": best.proposal_score - _score(state, side, unit, old) + _score(state, side, unit, move),
			}
	if replacement.is_empty():
		return candidates
	var result := candidates.duplicate()
	# Leave the lead plan and final defensive proposal in place.
	result[-2] = replacement
	return result


static func _score(state: Dictionary, side: String, unit: Dictionary, action: Dictionary) -> float:
	var advance := PureStatePlans._objective_progress_for_action(state, side, unit, action)
	return PureStatePlans._score_action(state, side, unit, action) + maxi(0, advance) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT


static func adjust(state: Dictionary, side: String, actions: Array, _replies: Array, breakdown: Dictionary) -> Dictionary:
	if breakdown.terminal != 0 or breakdown.draw or breakdown.termination_reason != "":
		return breakdown
	var bonus := 0.0
	for order in actions:
		if order.action_key == "fast_move":
			var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, order.unit_id).unit
			bonus = maxf(bonus, _priority(state, side, unit, order))
	if bonus == 0:
		return breakdown
	var result := breakdown.duplicate()
	result.fast_intercept = bonus
	result.total += bonus
	return result
