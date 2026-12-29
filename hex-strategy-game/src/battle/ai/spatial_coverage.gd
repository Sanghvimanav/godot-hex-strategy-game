extends RefCounted
## Raw visible coverage. Support is available fire, independent of teammates'
## selected orders. See docs/ai/spatial-coverage.md for phase assumptions.
const NAMES := [
	"legal_moves", "active_threats", "possible_active_damage",
	"passive_threats", "possible_passive_damage", "possible_damage",
	"active_support", "passive_support",
]


static func _covers(action: Dictionary, span: int) -> bool:
	return span >= action.get("min_range", 0) and span <= action.get("max_range", 0)


static func _contact(actions: Array, fast: bool, span: int) -> bool:
	if span == 0:
		return true
	for action in actions:
		if action.type == "fast move" or (not fast and action.type == "move"):
			if _covers(action, span):
				return true
	return false


static func _available(inputs: Dictionary, unit: Dictionary) -> Array:
	for effect in unit.get("effects", []):
		if effect.kind == "Stun" and effect.duration > 0 and not effect.get("pending_first_tick", false):
			return []
	var actions := []
	for action in inputs.capabilities[str(unit.unit_id)].actions.values():
		if not unit.get("max_energy", 0) or action.get("energy_consumption", 0) <= unit.energy:
			actions.append(action)
	return actions


static func features(view: Dictionary, inputs: Dictionary, order: Dictionary, _team: Dictionary) -> Array:
	var actor: Dictionary = TurnExecutionCore.find_unit_by_id(view, order.unit_id).unit
	var move: Dictionary = inputs.capabilities[str(order.unit_id)].actions[order.action_key]
	var destination: Array = order.end_point if order.path else actor.cell
	var values := [0, 0, 0, 0, 0, 0, 0, 0]
	for option in inputs.legal_actions:
		if option.unit_id == order.unit_id and option.path:
			values[0] += 1
	for group in view.groups:
		for unit in group.units:
			if unit.unit_id == order.unit_id:
				continue
			var actions := _available(inputs, unit)
			var active := 0
			var passive := 0
			for action in actions:
				var damage := int(action.get("damage", 0))
				if not damage:
					continue
				var fast: bool = action.type == "fast ability"
				var target: Array = actor.cell if fast and move.type != "fast move" else destination
				var span := HexGrid.hex_distance(unit.cell[0], unit.cell[1], target[0], target[1])
				if action.get("pattern") == "self":
					if _contact(actions, fast, span):
						passive = maxi(passive, damage)
				elif _covers(action, span):
					active = maxi(active, damage)
			if group.name != view.observer_group:
				values[1] += int(active > 0)
				values[2] += active
				values[3] += int(passive > 0)
				values[4] += passive
				values[5] += maxi(active, passive)
			else:
				values[6] += int(active > 0)
				values[7] += int(passive > 0)
	return values
