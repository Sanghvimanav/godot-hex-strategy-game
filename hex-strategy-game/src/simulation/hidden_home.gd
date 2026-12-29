extends RefCounted
## Estimate a deadline from unseen routes, without granting occupancy,
## target locks or a second bonus for dispatching another defender.
const Exit = preload("res://src/simulation/safe_exit.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")
const Rules = preload("res://src/simulation/pure_state_command_hex_rules.gd")


static func prepare(view: Dictionary, side: String, tracks: Dictionary) -> Dictionary:
	if view.get("observer_group") != side or not view.get("command_hexes", {}).has(side):
		return {}
	var home := Rules._cell_from_variant(view.command_hexes[side])
	var visible := {}
	for group in view.groups:
		if group.name == side:
			continue
		for enemy in group.units:
			visible[enemy.unit_id] = true
			if Exit._cell(enemy.cell) == home:
				# Once sight is restored, preserve an actual shot in the
				# limited pool. A possible arrival is now a visible holder.
				return {"home": home, "eta": 0, "weight": 200.0, "threat": enemy.unit_id, "confirmed": true}
	var risk := {}
	for id in tracks:
		var track: Dictionary = tracks[id]
		if visible.has(id) or track.age < 0 or track.age > 6 or track.cells.is_empty():
			continue
		var speed := _speed(TurnExecutionCore.get_unit_def(track.unit.def_path))
		var eta := 99
		var close := 0
		for cell in track.cells:
			var distance := HexGrid.hex_distance(cell.x, cell.y, home.x, home.y)
			if speed == 0 and distance > 0:
				continue
			var turns := ceili(float(distance) / maxi(1, speed))
			eta = mini(eta, turns)
			if turns <= 2:
				close += 1
		if eta > 2:
			continue
		# Reachable cells are possibilities, not calibrated probabilities.
		# Limit the influence of a single route in a diffuse, stale track.
		var concentration: float = float(close) / track.cells.size()
		var freshness := minf(1.0, (7.0 - track.age) / 4.0)
		var weight: float = (280.0 if eta <= 1 else 96.0) * freshness * (0.5 + 0.5 * concentration)
		if weight > risk.get("weight", 0.0):
			risk = {"home": home, "eta": eta, "weight": weight, "threat": id}
	return risk


static func _speed(definition: Dictionary) -> int:
	var speed := 0
	for key in definition.move_action_keys:
		if Actions.get_action_type(key) in TurnExecutionCore.MOVE_TYPES:
			speed = maxi(speed, Actions.get_action_config(key).max_range)
	return speed


## Entry requires a full turn of holding. After this order, a ranged
## defender must have a firing position by the beginning of the hold turn.
static func _readiness(view: Dictionary, unit: Dictionary, order: Dictionary, risk: Dictionary) -> float:
	var definition := TurnExecutionCore.get_unit_def(unit.def_path)
	var home: Vector2i = risk.home
	if risk.get("confirmed", false):
		if Footprint.estimate(view, [order]).has(home):
			return 1.0
		if not definition.passive_action_keys.is_empty() and Exit._landing(unit, order) == home:
			return 1.0
		return 0.0
	var landing := Exit._landing(unit, order)
	var distance := HexGrid.hex_distance(home.x, home.y, landing.x, landing.y)
	var gap := 99
	for key in definition.passive_action_keys:
		var config := Actions.get_action_config(key)
		if config.get("damage", 0) > 0 and config.get("pattern") == "self":
			gap = distance
			if distance == 0:
				return 1.0
	for key in definition.ability_action_keys:
		var config := Actions.get_action_config(key)
		if config.get("damage", 0) > 0 and config.has("max_range"):
			gap = mini(gap, absi(distance - clampi(distance, config.min_range, config.max_range)))
	if risk.eta == 0 and Footprint.estimate(view, [order]).has(home):
		return 1.0
	if gap == 99:
		return 0.0
	var speed := _speed(definition)
	if gap > 0 and speed == 0:
		return 0.0
	var moves := ceili(float(gap) / maxi(1, speed))
	var late := maxi(0, moves + 1 - risk.eta)
	return maxf(0.0, 1.0 - 0.25 * moves - 0.4 * late)


static func adjustment(view: Dictionary, side: String, actions: Array, data: Dictionary) -> float:
	if data.is_empty() or view.get("observer_group") != side:
		return 0.0
	var best := 0.0
	for order in actions:
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(view, order.unit_id).unit
		best = maxf(best, _readiness(view, unit, order, data))
	return best * data.weight


static func propose(view: Dictionary, side: String, rows: Array, data: Dictionary) -> Dictionary:
	if data.is_empty() or rows.is_empty() or view.get("observer_group") != side:
		return {}
	var lead: Dictionary = rows.front()
	var best := adjustment(view, side, lead.actions, data)
	var goal := PureStatePlans._enemy_command_hex(view, side)
	var proposal := {}
	for index in lead.actions.size():
		var old: Dictionary = lead.actions[index]
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(view, old.unit_id).unit
		if goal.has("cell") and (Exit._cell(unit.cell) == goal.cell or Exit._landing(unit, old) == goal.cell):
			continue
		for choice in PureStateLegalActions.get_legal_actions(view, unit.unit_id):
			var score: float = _readiness(view, unit, choice, data) * data.weight
			if score <= best:
				continue
			var orders: Array = lead.actions.duplicate()
			orders[index] = choice
			best = score
			var progress := 0
			for order in orders:
				var actor: Dictionary = TurnExecutionCore.find_unit_by_id(view, order.unit_id).unit
				progress += PureStatePlans._objective_progress_for_action(view, side, actor, order)
			proposal = {
				"actions": orders, "objective_progress": progress,
				"intent": PureStatePlanIntents.classify_plan(view, side, orders),
				"proposal_score": lead.proposal_score + Exit._score(view, side, unit, choice) - Exit._score(view, side, unit, old),
			}
	if not proposal.is_empty() and rows.any(func(row): return row.actions == proposal.actions):
		return {}
	return proposal
