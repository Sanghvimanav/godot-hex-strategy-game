extends RefCounted
class_name DistinctThreats
## Refine four already selected replies using the frozen own proposals.
## Both inputs come from planning, before simultaneous orders are revealed.


static func select(state: Dictionary, selected: Array, source: Array, own: Array) -> Array:
	if selected.size() != 4 or source.size() <= selected.size():
		return selected
	var destinations := PureStateCounterConditioning.get_condition_cells(own)
	for plan in own:
		for action in plan.actions:
			var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, action.unit_id).unit
			if unit.cell not in destinations:
				destinations.append(unit.cell)

	var hits := []
	var counts := {}
	for reply in selected:
		var cells := _threats(state, reply, destinations)
		hits.append(cells)
		for cell in cells:
			counts[cell] = counts.get(cell, 0) + 1

	# Keep the stronger shot and every advancing objective. Only displace
	# attacks whose entire plausible footprint another retained reply covers.
	for i in range(selected.size() - 1, -1, -1):
		if hits[i].is_empty() or selected[i].get("objective_progress", 0) > 0:
			continue
		if hits[i].any(func(cell): return counts[cell] == 1):
			continue
		for candidate in source:
			var threats := _threats(state, candidate, destinations)
			if threats.any(func(cell): return not counts.has(cell)):
				var revised := selected.duplicate()
				revised[i] = candidate.duplicate()
				revised[i].intent = PureStatePlanIntents.COMMIT
				return revised
	return selected


static func _threats(state: Dictionary, reply: Dictionary, destinations: Array) -> Array:
	var hits := []
	for action in reply.actions:
		var config := Actions.get_action_config(action.action_key)
		if config.get("damage", 0) <= 0:
			continue
		var origin: Array = TurnExecutionCore.find_unit_by_id(state, action.unit_id).unit.cell
		var cells := PureStatePlans._damage_cells_for_action(Vector2i(origin[0], origin[1]), action, config)
		for cell in cells:
			var target := [cell[0], cell[1]]
			if target in destinations and target not in hits:
				hits.append(target)
	return hits
