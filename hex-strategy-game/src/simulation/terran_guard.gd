extends RefCounted

const DamageFootprint = preload("res://src/simulation/damage_footprint.gd")


## Concentrate retained shots on a visible holder or a modeled entry.
## Keep the winner's companion orders once estimated damage is sufficient.
static func propose(
	state: Dictionary, best: Dictionary, choices: Dictionary, replies: Array, _ranked: Array
) -> Dictionary:
	if state.get("observer_group", "") != "terran" or not state.get("command_hexes", {}).has("terran"):
		return {}
	var home := PureStatePlans._cell_from_variant(state.command_hexes.terran, Vector2i.ZERO)
	var threat := _threat(state, home, replies)
	if threat.is_empty():
		return {}
	var origin := PureStatePlans._cell_from_variant(threat.cell, home)
	var orders: Array = best.actions.duplicate()
	var needed := int(threat.health) - int(DamageFootprint.estimate(state, orders).get(home, 0))
	var score := float(best.proposal_score)
	for i in orders.size():
		if needed <= 0:
			break
		var current: Dictionary = orders[i]
		if DamageFootprint.estimate(state, [current]).has(home):
			continue
		var shot := {}
		var covers_origin := false
		var hits := 0
		var original := {}
		for choice in choices.get(current.unit_id, []):
			if choice.action == current:
				original = choice
				continue
			var damage := DamageFootprint.estimate(state, [choice.action])
			if damage.has(home) and (shot.is_empty() or (damage.has(origin) and not covers_origin)):
				shot = choice
				hits = damage[home]
				covers_origin = damage.has(origin)
		if not shot.is_empty() and not original.is_empty():
			orders[i] = shot.action
			score += shot.score - original.score
			needed -= hits
	if orders == best.actions:
		return {}
	return {
		"actions": orders, "proposal_score": score,
		"intent": PureStatePlanIntents.classify_plan(state, "terran", orders),
	}


static func _threat(state: Dictionary, home: Vector2i, replies: Array) -> Dictionary:
	for side in state.groups:
		if side.name == "terran":
			continue
		for unit in side.units:
			if unit.health > 0 and PureStatePlans._cell_from_variant(unit.cell, home) == home:
				return unit
	# Ranked replies provide the tie-break between different potential entrants.
	for reply in replies:
		for action in reply.actions:
			if Actions.get_action_type(action.action_key) not in TurnExecutionCore.MOVE_TYPES:
				continue
			if PureStatePlans._cell_from_variant(action.end_point, Vector2i.ZERO) == home:
				return TurnExecutionCore.find_unit_by_id(state, action.unit_id).unit
	return {}
