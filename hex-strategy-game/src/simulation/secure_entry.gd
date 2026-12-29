extends RefCounted

const Rules = preload("res://src/simulation/pure_state_command_hex_rules.gd")


## The successor contains only the units from the player's observation.
## Estimate possible focus fire against stationary holders, without a rollout.
static func adjust(state: Dictionary, side: String, breakdown: Dictionary) -> Dictionary:
	var hexes: Dictionary = state.get("command_hexes", {})
	if hexes.size() != 2 or not hexes.has(side) or not breakdown.has("raw_objective"):
		return breakdown
	if breakdown.terminal != 0 or breakdown.draw or breakdown.termination_reason != "":
		return breakdown

	var raw: float = breakdown.raw_objective
	var owners := hexes.keys()
	for index in 2:
		var attacker: String = owners[index]
		var defender: String = owners[1 - index]
		var holders := Rules.occupants_on_enemy_command(state, attacker, defender, hexes)
		if holders.is_empty():
			continue
		# Damage affects every enemy stacked on the cell. One survivor suffices.
		var required := 0
		for id in holders:
			var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, id).unit
			required = maxi(required, unit.health)
		var target := Rules._cell_from_variant(hexes[defender])
		if _can_clear(state, defender, target, required):
			raw += Rules.OBJECTIVE_OCCUPANCY_WEIGHT * (1 if defender == side else -1)

	if raw == breakdown.raw_objective:
		return breakdown
	var result := breakdown.duplicate()
	result.raw_objective = raw
	result.objective = PureStateEvaluator._bounded_objective(raw)
	result.total += result.objective - breakdown.objective
	return result


static func _can_clear(state: Dictionary, defender: String, target: Vector2i, required: int) -> bool:
	for group in state.groups:
		if group.name != defender:
			continue
		for unit in group.units:
			var orders := PureStateLegalActions.get_legal_actions(state, unit.unit_id)
			if orders.is_empty():
				continue
			var origin := Rules._cell_from_variant(unit.cell)
			var passives: Array = TurnExecutionCore.get_unit_def(unit.def_path).passive_action_keys
			var best := 0
			for order in orders:
				var config := Actions.get_action_config(order.action_key)
				var damage := 0
				if config.has("damage") and target in PureStatePlans._damage_cells_for_action(origin, order, config):
					damage = config.damage
				# Marine and zergling passives strike their own cell after movement.
				for key in passives:
					var passive := Actions.get_action_config(key)
					var cell := origin
					if config.type in TurnExecutionCore.MOVE_TYPES \
							and Actions.ACTION_ORDER.find(config.type) < Actions.ACTION_ORDER.find(passive.type):
						cell = Rules._cell_from_variant(order.end_point)
					if cell == target and passive.pattern == "self":
						damage += passive.damage
				best = maxi(best, damage)
			# Alternative orders from one defender cannot stack.
			required -= best
			if required <= 0:
				return true
	return false
