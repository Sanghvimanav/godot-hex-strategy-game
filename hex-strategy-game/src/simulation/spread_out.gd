extends RefCounted
## Formation risk at the normal ability phase. A visible opponent may shoot
## an empty destination even when that shot missed the retained reply beam.

const Paths = preload("res://src/simulation/vary_paths.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")
const POSSIBLE_COST := 20.0
const PREDICTED_COST := 40.0


static func revise(state: Dictionary, side: String, candidates: Array, replies: Array) -> Array:
	if candidates.size() < 2 or state.get("observer_group") != side:
		return candidates
	# Keep the leading row. Spend at most one existing slot on a distinct
	# alternative to an exposed stack, preferring to replace a lower row.
	for i in range(candidates.size() - 1, 0, -1):
		var row: Dictionary = candidates[i]
		var risk := _risk(state, side, row.actions, replies)
		if risk == 0:
			continue
		var split := Paths.propose(state, side, row, {}, replies, candidates)
		if split.is_empty() or _risk(state, side, split.actions, replies) >= risk:
			continue
		var revised := candidates.duplicate()
		revised[i] = split
		return revised
	return candidates


static func adjust(state: Dictionary, side: String, actions: Array, replies: Array,
		breakdown: Dictionary, row_cache: Variant = null) -> Dictionary:
	if state.get("observer_group") != side or not breakdown.get("valid", true):
		return breakdown
	if breakdown.terminal != 0 or breakdown.get("draw", false) or breakdown.get("termination_reason", "") != "":
		return breakdown
	# Only risk is invariant across replies. Each leaf keeps its own guards and score.
	var cost: float
	if row_cache == null:
		cost = _risk(state, side, actions, replies)
	elif row_cache.has("cost"):
		cost = row_cache.cost
		row_cache.reuses += 1
	else:
		cost = _risk(state, side, actions, replies)
		row_cache.cost = cost
		row_cache.reuses = 0
	if cost == 0:
		return breakdown
	var result := breakdown.duplicate()
	result.spread_out = -cost
	result.total -= cost
	return result


static func _risk(state: Dictionary, side: String, actions: Array, replies: Array) -> float:
	var positions := {}
	for unit in PureStatePlans._find_group(state, side).units:
		if unit.health > 0:
			positions[unit.unit_id] = Vector2i(unit.cell[0], unit.cell[1])
	var arrivals := {}
	for action in actions:
		if Actions.get_action_type(action.action_key) not in ["fast move", "move"]:
			continue
		var cell := Vector2i(action.end_point[0], action.end_point[1])
		positions[action.unit_id] = cell
		arrivals[cell] = true

	var stacks := []
	var destinations := positions.values()
	for cell in arrivals:
		if destinations.count(cell) > 1:
			stacks.append(cell)
	if stacks.is_empty():
		return 0.0

	# Charge once for a shared hit, independent of duplicate reply rows.
	for reply in replies:
		if _can_hit(state, reply.actions, stacks):
			return PREDICTED_COST
	for group in state.groups:
		if group.name == side:
			continue
		for unit in group.units:
			var legal := PureStateLegalActions.get_legal_actions(state, unit.unit_id)
			if _can_hit(state, legal, stacks):
				return POSSIBLE_COST
	return 0.0


static func _can_hit(state: Dictionary, actions: Array, stacks: Array) -> bool:
	for action in actions:
		if Actions.get_action_type(action.action_key) != "ability":
			continue
		var hits := Footprint.estimate(state, [action])
		if stacks.any(func(cell): return hits.has(cell)):
			return true
	return false
