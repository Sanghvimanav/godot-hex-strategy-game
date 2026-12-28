extends RefCounted

const Rules = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const SecureEntry = preload("res://src/simulation/secure_entry.gd")
const Paths = preload("res://src/simulation/vary_paths.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")
# After canceling the advance, allow a one-step retreat to escape lethal fire.
const EXPOSED_COST := 50.0


static func _isolated(state: Dictionary, side: String, id: int, target: Vector2i) -> bool:
	for ally in PureStatePlans._find_group(state, side).units:
		if ally.unit_id == id or ally.health <= 0:
			continue
		var cell := Rules._cell_from_variant(ally.cell)
		if HexGrid.hex_distance(cell.x, cell.y, target.x, target.y) <= 2:
			return false
	return true


## A defender could have moved during entry even if that reply was pruned.
## Check its legal firing orders at the new origin for the following turn.
static func _can_approach(state: Dictionary, after: Dictionary, defender: String, target: Vector2i) -> bool:
	var projected := after.duplicate(true)
	for enemy in PureStatePlans._find_group(state, defender).units:
		var found := TurnExecutionCore.find_unit_by_id(projected, enemy.unit_id)
		if found.is_empty() or found.unit.health <= 0:
			continue
		var origin: Array = found.unit.cell
		for move in PureStateLegalActions.get_legal_actions(state, enemy.unit_id):
			if not Paths._moves(move) or move.end_point == origin:
				continue
			found.unit.cell = move.end_point
			var orders := PureStateLegalActions.get_legal_actions(projected, enemy.unit_id)
			if Footprint.estimate(projected, orders).has(target):
				return true
		found.unit.cell = origin
	return false


static func adjust(state: Dictionary, side: String, next_state: Dictionary, breakdown: Dictionary) -> Dictionary:
	if state.get("observer_group") != side or breakdown.terminal != 0 or breakdown.draw or breakdown.termination_reason != "":
		return breakdown
	var hexes: Dictionary = next_state.get("command_hexes", {})
	if hexes.size() != 2 or not hexes.has(side):
		return breakdown
	for defender in hexes:
		if defender == side:
			continue
		var ids := Rules.occupants_on_enemy_command(next_state, side, defender, hexes)
		if ids.size() != 1 or ids[0] in Rules.occupants_on_enemy_command(state, side, defender, hexes):
			return breakdown
		var target := Rules._cell_from_variant(hexes[defender])
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(next_state, ids[0]).unit
		if unit.health != 1 or not _isolated(next_state, side, unit.unit_id, target):
			return breakdown
		var exposed := SecureEntry._can_clear(next_state, defender, target, 1)
		if not exposed and not _can_approach(state, next_state, defender, target):
			return breakdown
		var result := breakdown.duplicate()
		# SecureEntry has already removed the bonus for modeled lethal fire.
		if not exposed:
			result.raw_objective -= Rules.OBJECTIVE_OCCUPANCY_WEIGHT
			result.objective = PureStateEvaluator._bounded_objective(result.raw_objective)
			result.total += result.objective - breakdown.objective
		# Cancel only the distance gained by this entry. Preserve the raw
		# objective breakdown and any simultaneous progress by the opponent.
		var before := Rules._nearest_living_distance(state, side, target)
		var without_advance: float = result.raw_objective - maxi(0, before) * Rules.OBJECTIVE_DISTANCE_WEIGHT
		result.supported_hold = PureStateEvaluator._bounded_objective(without_advance) - result.objective - EXPOSED_COST
		result.total += result.supported_hold
		return result
	return breakdown


## Keep both the leading plan and fast pursuit. Try the latter's orders
## first so an isolated runner can delay without abandoning a separate kill.
static func revise(state: Dictionary, side: String, candidates: Array, replies: Array) -> Array:
	if candidates.size() < 3 or state.get("observer_group") != side:
		return candidates
	var goal := PureStatePlans._enemy_command_hex(state, side)
	if goal.is_empty():
		return candidates
	var sources := range(candidates.size())
	sources.erase(candidates.size() - 2)
	sources.push_front(candidates.size() - 2)
	for source in sources:
		var row: Dictionary = candidates[source]
		for i in row.actions.size():
			var entry: Dictionary = row.actions[i]
			if not Paths._moves(entry) or Paths._target(entry) != goal.cell:
				continue
			var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, entry.unit_id).unit
			if unit.health != 1 or not _isolated(state, side, unit.unit_id, goal.cell):
				continue
			var slot := _replacement(candidates, source, entry)
			if slot < 0:
				continue
			var alternative := _delay(state, side, unit, row, i, candidates, replies)
			if alternative.is_empty():
				continue
			var result := candidates.duplicate()
			result[slot] = alternative
			return result
	return candidates


static func _replacement(candidates: Array, source: int, entry: Dictionary) -> int:
	var fallback := -1
	for slot in range(candidates.size() - 1, 0, -1):
		if slot == candidates.size() - 2 or slot == source:
			continue
		if entry in candidates[slot].actions:
			return slot
		if fallback < 0:
			fallback = slot
	return fallback


static func _delay(state: Dictionary, side: String, unit: Dictionary, row: Dictionary,
		index: int, candidates: Array, replies: Array) -> Dictionary:
	var predicted := {}
	for reply in replies:
		var hazards := Footprint.estimate(state, reply.actions)
		for order in reply.actions:
			if Paths._moves(order):
				hazards[Paths._target(order)] = true
		for cell in hazards:
			predicted[cell] = predicted.get(cell, 0) + 1
	var possible := {}
	var enemies := []
	for group in state.groups:
		if group.name == side:
			continue
		for enemy in group.units:
			if enemy.health <= 0:
				continue
			enemies.append(Rules._cell_from_variant(enemy.cell))
			var legal := PureStateLegalActions.get_legal_actions(state, enemy.unit_id)
			for cell in Footprint.estimate(state, legal):
				possible[cell] = possible.get(cell, 0) + 1
	var entry: Dictionary = row.actions[index]
	var goal := Paths._target(entry)
	var best := {}
	var priority := Vector3i.ZERO
	for order in PureStateLegalActions.get_legal_actions(state, unit.unit_id):
		if not Paths._moves(order) and order.action_key not in PureStatePlans.REST_ACTION_KEYS:
			continue
		var cell := Paths._target(order)
		if cell == goal or cell in enemies:
			continue
		var actions: Array = row.actions.duplicate()
		actions[index] = order
		if candidates.any(func(other): return other.actions == actions):
			continue
		# A possible shot should break ties, not veto every escape.
		var separation := 0
		for enemy in enemies:
			separation += HexGrid.hex_distance(cell.x, cell.y, enemy.x, enemy.y)
		var rank := Vector3i(-predicted.get(cell, 0), -possible.get(cell, 0), separation)
		if not best.is_empty() and rank <= priority:
			continue
		priority = rank
		var score := Paths._score(state, side, unit, order, [])
		best = {
			"actions": actions,
			"intent": PureStatePlanIntents.classify_plan(state, side, actions),
			"proposal_score": row.proposal_score - Paths._score(state, side, unit, entry, []) + score,
		}
	return best
