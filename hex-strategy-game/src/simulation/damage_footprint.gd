extends RefCounted


## Estimated active damage before movement or effects, keyed by target cell.
static func estimate(state: Dictionary, actions: Array) -> Dictionary:
	var damage := {}
	for action in actions:
		var config := Actions.get_action_config(action.action_key)
		if config.get("damage", 0) <= 0:
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, action.unit_id).unit
		var origin := Vector2i(unit.cell[0], unit.cell[1])
		for raw in PureStatePlans._damage_cells_for_action(origin, action, config):
			var cell := PureStatePlans._cell_from_variant(raw, origin)
			damage[cell] = damage.get(cell, 0) + config.damage
	return damage
