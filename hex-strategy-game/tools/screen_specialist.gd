extends GameplayAI
## Local scripted stress opponents. No search or access to submitted orders.

func plan_turn(world: Dictionary, match_id: String, turn_number: int,
		group_name: String, opponent_group_name: String, settings: Dictionary = {}) -> Dictionary:
	var view := observe(world, match_id, turn_number, group_name)
	var policy: String = settings.specialist
	var goal: Array = view.command_hexes[opponent_group_name]
	var actions := []
	var targets := []
	var own := []
	for group in view.groups:
		if group.name == group_name:
			own = group.units
			continue
		for enemy in group.units:
			var moves := []
			for order in PureStateLegalActions.get_legal_actions(view, enemy.unit_id):
				if not order.path.is_empty():
					moves.append(order.end_point)
			targets.append({"cell": enemy.cell, "moves": moves})
	for unit in own:
		var best := {}
		var score := 0
		for action in PureStateLegalActions.get_legal_actions(view, unit.unit_id):
			var cell: Array = action.end_point
			var value := 0
			if not action.path.is_empty():
				value = _distance(unit.cell, goal) - _distance(cell, goal)
				if policy == "rush":
					value *= 100
			elif Actions.get_action_config(action.action_key).get("damage", 0) > 0:
				for target in targets:
					if cell == target.cell:
						value = maxi(value, 10)
					if cell not in target.moves:
						continue
					if policy == "predictive" and _distance(cell, view.command_hexes[group_name]) < _distance(target.cell, view.command_hexes[group_name]):
						value = maxi(value, 30 - _distance(cell, view.command_hexes[group_name]))
					if policy == "retreat" and _distance(cell, unit.cell) > _distance(target.cell, unit.cell):
						value = maxi(value, 30 - _distance(cell, goal))
			if value > score:
				score = value
				best = action
		if not best.is_empty():
			actions.append(best)
	return {"valid": true, "actions": actions}


static func _distance(a: Array, b: Array) -> int:
	return HexGrid.hex_distance(a[0], a[1], b[0], b[1])
