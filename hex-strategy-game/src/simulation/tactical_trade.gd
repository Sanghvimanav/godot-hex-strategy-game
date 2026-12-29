extends RefCounted

const Rules = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")
const HIT := 15.0
const FINISH := 25.0
const STUN := 30.0
const MAX_ADJUSTMENT := 75.0


## Only score exchanges resolved by this reply. Proximity alone is no reason
## to withdraw, and actual damage and casualties already carry material value.
static func adjust(state: Dictionary, side: String, next_state: Dictionary, breakdown: Dictionary) -> Dictionary:
	if state.get("observer_group") != side or breakdown.terminal != 0 or breakdown.draw or breakdown.termination_reason != "":
		return breakdown
	var survivors := {}
	for group in next_state.groups:
		for unit in group.units:
			if unit.health > 0:
				survivors[unit.unit_id] = unit

	var given := 0.0
	var taken := 0.0
	var wounded := []
	for group in state.groups:
		for unit in group.units:
			if unit.health <= 0:
				continue
			var after: Dictionary = survivors.get(unit.unit_id, {})
			var loss: int = maxi(0, unit.health - after.get("health", 0))
			var cost := loss * HIT
			if after.is_empty():
				cost += FINISH
			else:
				if TurnExecutionCore._unit_has_stun(after) and not TurnExecutionCore._unit_has_stun(unit):
					cost += STUN
				if loss > 0 and after.health == 1:
					cost += HIT
			if group.name == side:
				taken += cost
				if loss > 0 and not after.is_empty():
					wounded.append(after)
			else:
				given += cost

	var delta := given - taken
	if given == 0 and not wounded.is_empty():
		var coverage := {}
		var goal := PureStatePlans._enemy_command_hex(next_state, side)
		for unit in wounded:
			var cell := Rules._cell_from_variant(unit.cell)
			if goal.has("cell") and cell == goal.cell:
				# Occupying the objective buys capture pressure even without a hit.
				delta += HIT
			elif not _supported(next_state, side, unit.unit_id, cell, coverage):
				delta -= 2 * HIT
	if delta == 0:
		return breakdown
	var result := breakdown.duplicate()
	result.tactical_trade = clampf(delta, -MAX_ADJUSTMENT, MAX_ADJUSTMENT)
	result.total += result.tactical_trade
	return result


## A supporting unit must have a legal way to hit an enemy on the
## wounded unit's destination next turn. Cache per leaf for multiple hits.
static func _supported(state: Dictionary, side: String, id: int, cell: Vector2i, coverage: Dictionary) -> bool:
	for ally in PureStatePlans._find_group(state, side).units:
		if ally.unit_id == id or ally.health <= 0:
			continue
		if not coverage.has(ally.unit_id):
			coverage[ally.unit_id] = _coverage(state, ally)
		if coverage[ally.unit_id].has(cell):
			return true
	return false


static func _coverage(state: Dictionary, ally: Dictionary) -> Dictionary:
	var orders := PureStateLegalActions.get_legal_actions(state, ally.unit_id)
	if orders.is_empty():
		return {}
	var cells := Footprint.estimate(state, orders)
	var origin := Rules._cell_from_variant(ally.cell)
	for key in TurnExecutionCore.get_unit_def(ally.def_path).passive_action_keys:
		var passive := Actions.get_action_config(key)
		if passive.get("pattern") != "self" or passive.get("damage", 0) <= 0:
			continue
		for order in orders:
			var phase := Actions.get_action_type(order.action_key)
			if phase in TurnExecutionCore.MOVE_TYPES and Actions.ACTION_ORDER.find(phase) < Actions.ACTION_ORDER.find(passive.type):
				cells[Rules._cell_from_variant(order.end_point)] = true
			else:
				cells[origin] = true
	return cells
