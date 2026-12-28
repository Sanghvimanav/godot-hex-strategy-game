extends RefCounted

const Footprint = preload("res://src/simulation/damage_footprint.gd")


## Offer one escape from a potentially lethal landing. The ordinary search
## still decides whether survival is worth abandoning the incumbent order.
static func revise(state: Dictionary, side: String, candidates: Array, replies: Array) -> Array:
	if candidates.size() < 2 or state.get("observer_group") != side:
		return candidates
	var enemies := []
	for group in state.groups:
		if group.name != side:
			enemies.append_array(group.units)
	if enemies.is_empty():
		return candidates
	var danger := _threats(state, enemies, replies)
	var lead: Dictionary = candidates.front()
	var replacement := {}
	var clearance := -1
	var least_damage := 2147483647
	var slot := 1
	for index in lead.actions.size():
		var old: Dictionary = lead.actions[index]
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		if _worst_damage(danger, unit, old) < unit.health:
			continue
		for move in PureStateLegalActions.get_legal_actions(state, unit.unit_id):
			if not _moves(move):
				continue
			var damage := _worst_damage(danger, unit, move)
			if damage >= unit.health or damage > least_damage:
				continue
			var nearest := 999
			for enemy in enemies:
				nearest = mini(nearest, HexGrid.hex_distance(move.end_point[0], move.end_point[1], enemy.cell[0], enemy.cell[1]))
			if damage == least_damage and nearest <= clearance:
				continue
			var orders: Array = lead.actions.duplicate()
			orders[index] = move
			if candidates.any(func(row): return row.actions == orders):
				continue
			least_damage = damage
			clearance = nearest
			slot = _replacement_slot(candidates, unit, old)
			replacement = {
				"actions": orders,
				"intent": PureStatePlanIntents.classify_plan(state, side, orders),
				"proposal_score": lead.proposal_score - _score(state, side, unit, old) + _score(state, side, unit, move),
			}
	if replacement.is_empty():
		return candidates
	var result := candidates.duplicate()
	result[slot] = replacement
	return result


## Include the stationary case even if every retained reply moves. Combine
## simultaneous hits within a reply, never across mutually exclusive replies.
static func _threats(state: Dictionary, enemies: Array, replies: Array) -> Array:
	var passive := {}
	for enemy in enemies:
		for key in TurnExecutionCore.get_unit_def(enemy.def_path).passive_action_keys:
			var config := Actions.get_action_config(key)
			if config.get("pattern") == "self" and config.get("damage", 0) > 0:
				passive[enemy.unit_id] = {"cell": _cell(enemy.cell), "damage": config.damage, "fast": config.type == "fast ability"}
	var threats := []
	for reply in replies + [{"actions": []}]:
		var damage := Footprint.estimate(state, reply.actions)
		var early := {}
		var arrivals := {}
		for order in reply.actions:
			if _moves(order):
				arrivals[order.unit_id] = _cell(order.end_point)
		for id in passive:
			var hit: Dictionary = passive[id]
			var cells := early if hit.fast else damage
			var cell: Vector2i = arrivals.get(id, hit.cell)
			cells[cell] = cells.get(cell, 0) + hit.damage
		threats.append({"early": early, "late": damage})
	return threats


static func _landing(unit: Dictionary, order: Dictionary) -> Vector2i:
	return _cell(order.end_point if _moves(order) else unit.cell)


static func _worst_damage(threats: Array, unit: Dictionary, order: Dictionary) -> int:
	var landing := _landing(unit, order)
	# Only fast movers have left their origin when fast passives strike.
	var early := landing if Actions.get_action_type(order.action_key) == "fast move" else _cell(unit.cell)
	var worst := 0
	for threat in threats:
		worst = maxi(worst, threat.early.get(early, 0) + threat.late.get(landing, 0))
	return worst


## Prefer a repeated lethal landing over displacing a distinct cover order.
## Keep the penultimate pursuit slot when there is another option.
static func _replacement_slot(candidates: Array, unit: Dictionary, old: Dictionary) -> int:
	var landing := _landing(unit, old)
	for index in range(1, candidates.size()):
		if index == candidates.size() - 2:
			continue
		for order in candidates[index].actions:
			if order.unit_id == unit.unit_id and _landing(unit, order) == landing:
				return index
	return 1


static func _cell(raw: Array) -> Vector2i:
	return Vector2i(raw[0], raw[1])


static func _moves(order: Dictionary) -> bool:
	return Actions.get_action_type(order.action_key) in ["fast move", "move"]


static func _score(state: Dictionary, side: String, unit: Dictionary, order: Dictionary) -> float:
	var progress := PureStatePlans._objective_progress_for_action(state, side, unit, order)
	return PureStatePlans._score_action(state, side, unit, order) + maxi(0, progress) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT


static func adjust(_state: Dictionary, _side: String, _actions: Array, _replies: Array, breakdown: Dictionary) -> Dictionary:
	return breakdown
