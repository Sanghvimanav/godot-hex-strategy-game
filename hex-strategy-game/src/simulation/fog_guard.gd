extends RefCounted

const Footprint = preload("res://src/simulation/damage_footprint.gd")
const MEMORY_TURNS := 3
const WARNING_DISTANCE := 3
const MAX_DEFENDERS := 2


## Substitute one coordinated return in the final slot. Preserve the incumbent
## and all companion orders that aren't needed to cover Command.
static func revise(state: Dictionary, side: String, candidates: Array, replies: Array, measured := false) -> Array:
	if candidates.size() < 2:
		return candidates
	var risk := _risk(state, side, replies, measured)
	if risk.is_empty():
		return candidates
	var orders: Array = candidates[0].actions.duplicate()
	var options := []
	for index in orders.size():
		var order: Dictionary = orders[index]
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, order.unit_id).unit
		var definition := TurnExecutionCore.get_unit_def(unit.def_path)
		var best := order
		var value := _coverage(state, risk, unit, definition, order)
		for choice in PureStateLegalActions.get_legal_actions(state, order.unit_id):
			var score := _coverage(state, risk, unit, definition, choice)
			if score > value:
				value = score
				best = choice
		if value > 0:
			options.append({"index": index, "action": best, "value": value})
	options.sort_custom(func(a, b):
		return a.value > b.value if a.value != b.value else a.index < b.index
	)
	var proposal := float(candidates[0].proposal_score)
	for option in options.slice(0, risk.count):
		var old: Dictionary = orders[option.index]
		if old == option.action:
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		proposal += _proposal(state, side, unit, option.action) - _proposal(state, side, unit, old)
		orders[option.index] = option.action
	for row in candidates:
		if row.actions == orders:
			return candidates
	var result := candidates.duplicate()
	result[-1] = {
		"actions": orders, "proposal_score": proposal,
		"intent": PureStatePlanIntents.classify_plan(state, side, orders),
	}
	return result


static func _proposal(state: Dictionary, side: String, unit: Dictionary, order: Dictionary) -> float:
	var progress := PureStatePlans._objective_progress_for_action(state, side, unit, order)
	return PureStatePlans._score_action(state, side, unit, order) + maxi(0, progress) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT


## This prior is computed only from the pre-turn view and shared reply pool.
## Never insert a remembered enemy into the simulator or change adjudication.
static func adjust(state: Dictionary, side: String, actions: Array, replies: Array, breakdown: Dictionary, measured := false, race: Dictionary = {}) -> Dictionary:
	if not breakdown.has("raw_objective") or breakdown.terminal != 0 or breakdown.draw or breakdown.termination_reason != "":
		return breakdown
	var risk := _risk(state, side, replies, measured)
	if risk.is_empty():
		return breakdown
	var values := []
	for order in actions:
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, order.unit_id).unit
		if not race.is_empty() and not risk.urgent and order.unit_id == race.runner \
				and Actions.get_action_type(order.action_key) in TurnExecutionCore.MOVE_TYPES \
				and _distance(order.end_point, race.target) > race.distance:
			continue
		values.append(_coverage(state, risk, unit, TurnExecutionCore.get_unit_def(unit.def_path), order))
	values.sort()
	var bonus := 0.0
	for i in mini(values.size(), risk.count):
		bonus += values[-1 - i]
	var result := breakdown.duplicate()
	result["fog_guard"] = bonus
	result.total += bonus
	return result


static func _risk(state: Dictionary, side: String, replies: Array, measured := false, radius := WARNING_DISTANCE) -> Dictionary:
	if state.get("observer_group") != side or not state.get("command_hexes", {}).has(side):
		return {}
	var home := PureStateCommandHexRules._cell_from_variant(state.command_hexes[side])
	var entrants := {}
	var occupied := false
	for reply in replies:
		for order in reply.actions:
			if Actions.get_action_type(order.action_key) in TurnExecutionCore.MOVE_TYPES and _distance(order.end_point, home) == 0:
				entrants[order.unit_id] = true
	var visible := {}
	var nearest := radius + 1
	var health := 0
	for group in state.groups:
		if group.name == side:
			continue
		for unit in group.units:
			visible[unit.unit_id] = true
			occupied = occupied or _distance(unit.cell, home) == 0
			var distance := 0 if entrants.has(unit.unit_id) else _distance(unit.cell, home)
			if distance <= nearest:
				health = maxi(health, unit.health) if distance == nearest else unit.health
				nearest = distance
	for seen in state.get("last_seen", {}).values():
		var age := int(state.get("turn_number", -1)) - int(seen.turn)
		if age < 1 or age > MEMORY_TURNS or visible.has(seen.unit.unit_id):
			continue
		var distance := _distance(seen.unit.cell, home)
		if distance <= radius and distance - age <= nearest:
			var possible := maxi(0, distance - age)
			health = maxi(health, seen.unit.health) if possible == nearest else seen.unit.health
			nearest = possible
	if nearest > radius:
		return {}
	# A remembered position can justify keeping a defender in range.
	# Only a visible holder or a modeled entry warrants a shot at home.
	var confirmed := occupied or not entrants.is_empty()
	return {
		"home": home, "nearest": nearest, "urgent": confirmed if measured else nearest <= 1,
		"count": mini(MAX_DEFENDERS, health),
		"weight": 12.0 if measured and not confirmed else 48.0,
		"shot": 160.0 if measured and not occupied else 200.0,
	}


## Prefer damage on the entry turn. Otherwise close the gap to firing range,
## including the exact two-hex ring required by Needle Spine.
static func _coverage(state: Dictionary, risk: Dictionary, unit: Dictionary, definition: Dictionary, order: Dictionary) -> float:
	if risk.urgent and Footprint.estimate(state, [order]).has(risk.home):
		return risk.shot
	var moving := Actions.get_action_type(order.action_key) in TurnExecutionCore.MOVE_TYPES
	var distance := _distance(order.end_point if moving else unit.cell, risk.home)
	var gap := 99
	if not definition.passive_action_keys.is_empty():
		if distance == 0 and risk.urgent:
			return risk.shot
		gap = distance
	for key in definition.ability_action_keys:
		var config := Actions.get_action_config(key)
		if config.get("damage", 0) > 0 and config.has("max_range"):
			gap = mini(gap, absi(distance - clampi(distance, config.min_range, config.max_range)))
	return risk.weight * maxi(0, 3 - gap)


static func _distance(cell: Variant, home: Vector2i) -> int:
	return HexGrid.hex_distance(cell[0], cell[1], home.x, home.y)


## Only protect a unique leader with a retained forward move. Distance is
## a geometric estimate, not a prediction of the opponent's next order.
static func race_runner(state: Dictionary, side: String, candidates: Array, replies: Array) -> Dictionary:
	var risk := _risk(state, side, replies, true)
	if risk.is_empty() or risk.urgent or risk.nearest < 2 or state.command_hexes.size() != 2:
		return {}
	var target := Vector2i.ZERO
	for owner in state.command_hexes:
		if owner != side:
			target = PureStateCommandHexRules._cell_from_variant(state.command_hexes[owner])
	var visible := false
	var runner := {}
	for group in state.groups:
		for unit in group.units:
			if unit.health <= 0:
				continue
			if group.name != side:
				if _distance(unit.cell, risk.home) == risk.nearest:
					visible = true
				continue
			var distance := _distance(unit.cell, target)
			if distance < risk.nearest:
				return {}
			if distance == risk.nearest:
				if not runner.is_empty():
					return {}
				runner = {"runner": unit.unit_id, "target": target, "distance": distance}
	if not visible or runner.is_empty():
		return {}
	for row in candidates:
		for order in row.actions:
			if order.unit_id == runner.runner and Actions.get_action_type(order.action_key) in TurnExecutionCore.MOVE_TYPES \
					and _distance(order.end_point, target) < runner.distance:
				return runner
	return {}
