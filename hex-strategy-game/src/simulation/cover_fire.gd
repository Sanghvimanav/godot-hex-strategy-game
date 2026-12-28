extends RefCounted

const Lead = preload("res://src/simulation/lead_shot.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")


static func _cell(value: Variant) -> Vector2i:
	return PureStatePlans._cell_from_variant(value, Vector2i.ZERO)


static func _closing(pursuers: Array, target: Vector2i) -> bool:
	for pair in pursuers:
		var start: Vector2i = pair[0]
		var finish: Vector2i = pair[1]
		if HexGrid.hex_distance(finish.x, finish.y, target.x, target.y) == 1 \
				and HexGrid.hex_distance(start.x, start.y, target.x, target.y) > 1:
			return true
	return false


static func _near(a: Vector2i, b: Vector2i) -> bool:
	return HexGrid.hex_distance(a.x, a.y, b.x, b.y) <= 2


## A worker walking onto a visible Marine risks a passive strike even if
## some modeled replies vacate the hex. Do not reward taking that risk.
static func _passive_threat(state: Dictionary, side: String, cell: Vector2i) -> bool:
	for group in state.groups:
		if group.name == side:
			continue
		for enemy in group.units:
			if enemy.health > 0 and _cell(enemy.cell) == cell:
				if "attack_passive_normal" in TurnExecutionCore.get_unit_def(enemy.def_path).passive_action_keys:
					return true
	return false


## Count each visible defender once per modeled reply. A normal mover takes
## fast passive damage at its origin, then faces ranged fire at its destination.
static func _targets(state: Dictionary, side: String, orders: Array, replies: Array) -> Dictionary:
	var contact := {}
	var pursuers := []
	var advances := []
	var damage: int = Actions.get_action_config("attack_passive").damage
	for order in orders:
		if Actions.get_action_type(order.action_key) not in ["fast move", "move"]:
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, order.unit_id).unit
		var end := _cell(order.end_point)
		var definition := TurnExecutionCore.get_unit_def(unit.def_path)
		if order.action_key == "fast_move" and "attack_passive" in definition.passive_action_keys:
			pursuers.append([_cell(unit.cell), end])
			contact[end] = contact.get(end, 0) + damage
		if "mine_crystal" in definition.ability_action_keys and PureStatePlans._objective_progress_for_action(state, side, unit, order) > 0:
			if not _passive_threat(state, side, end):
				advances.append(end)
	if contact.is_empty() and advances.is_empty():
		return {}
	var targets := {}
	for reply in replies:
		var moves := {}
		for order in reply.actions:
			if Actions.get_action_type(order.action_key) in ["fast move", "move"]:
				moves[order.unit_id] = order
		for group in state.groups:
			if group.name == side:
				continue
			var command = state.get("command_hexes", {}).get(group.name)
			for enemy in group.units:
				var move: Dictionary = moves.get(enemy.unit_id, {})
				var origin := _cell(enemy.cell)
				var end := _cell(move.get("end_point", origin))
				var fast := not move.is_empty() and Actions.get_action_type(move.action_key) == "fast move"
				var hit: int = contact.get(end if fast else origin, 0)
				if hit >= enemy.health:
					continue
				var defending := command != null and end == _cell(command) and contact.has(end)
				var pursued := hit > 0 or (not fast and _closing(pursuers, origin))
				if not defending and not pursued and not advances.any(func(cell): return _near(cell, end)):
					continue
				if not targets.has(end):
					targets[end] = []
				targets[end].append(enemy.health - hit)
	return targets


## Edit a single legal shot, retaining every other order. The candidate may
## itself advance toward Command, so a progress-only pool still has a slot.
static func revise(state: Dictionary, side: String, candidates: Array, replies: Array) -> Array:
	if candidates.size() < 4 or replies.is_empty():
		return candidates
	var slot := candidates.size() - 3
	var seen := {}
	for row in candidates:
		seen[PureStatePlans._plan_signature(row.actions)] = true
	var shots := {}
	var best_gain := 0
	var replacement := {}
	for source in [candidates.size() - 2, 0, slot]:
		var row: Dictionary = candidates[source]
		var targets := _targets(state, side, row.actions, replies)
		if targets.is_empty():
			continue
		var baseline := Lead._hits(Footprint.estimate(state, row.actions.filter(Lead._normal_shot)), targets)
		for index in row.actions.size():
			var old: Dictionary = row.actions[index]
			var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
			var progress := PureStatePlans._objective_progress_for_action(state, side, unit, old)
			if not shots.has(old.unit_id):
				shots[old.unit_id] = PureStateLegalActions.get_legal_actions(state, old.unit_id).filter(Lead._normal_shot)
			for shot in shots[old.unit_id]:
				var actions: Array = row.actions.duplicate()
				actions[index] = shot
				var hits := Lead._hits(Footprint.estimate(state, actions.filter(Lead._normal_shot)), targets)
				if hits - baseline <= best_gain or seen.has(PureStatePlans._plan_signature(actions)):
					continue
				best_gain = hits - baseline
				var score := float(row.proposal_score) - PureStatePlans._score_action(state, side, unit, old)
				replacement = {
					"actions": actions, "intent": PureStatePlanIntents.classify_plan(state, side, actions),
					"proposal_score": score + PureStatePlans._score_action(state, side, unit, shot)
							- maxi(progress, 0) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT,
					"objective_progress": row.get("objective_progress", 0) - progress,
				}
	if replacement.is_empty():
		return candidates
	var result := candidates.duplicate()
	result[slot] = replacement
	return result


static func adjust(state: Dictionary, side: String, actions: Array, replies: Array,
		breakdown: Dictionary, row_cache: Variant = null) -> Dictionary:
	if replies.is_empty() or not breakdown.get("valid", true) or breakdown.get("terminal", 0) != 0 \
			or breakdown.get("draw", false) or breakdown.get("termination_reason", "") != "":
		return breakdown
	# Only the hit count depends exclusively on the fixed row inputs.
	var hits: int
	if row_cache != null and row_cache.has("hits"):
		hits = row_cache.hits
		row_cache.reuses += 1
	else:
		var targets := _targets(state, side, actions, replies)
		hits = 0
		if not targets.is_empty():
			var shots := Footprint.estimate(state, actions.filter(Lead._normal_shot))
			hits = Lead._hits(shots, targets)
		if row_cache != null:
			row_cache.hits = hits
			row_cache.reuses = 0
	if hits == 0:
		return breakdown
	var result := breakdown.duplicate()
	result.cover_fire = minf(12.0, 12.0 * hits / replies.size())
	result.total += result.cover_fire
	return result
