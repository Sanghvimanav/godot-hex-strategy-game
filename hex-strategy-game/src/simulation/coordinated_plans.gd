extends RefCounted

const Escape = preload("res://src/simulation/safe_exit.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")
const Lead = preload("res://src/simulation/lead_shot.gd")


## A shooter commits to staying on its hex. Offer one joint alternative:
## sidestep incoming fire and return fire at a modeled shooter. Stun affects
## later turns, so never count it as protection from the simultaneous shot.
static func revise(state: Dictionary, side: String, own: Array, replies: Array) -> Array:
	if state.get("observer_group") != side or own.size() < 3:
		return own
	var enemies := []
	for group in state.groups:
		if group.name != side:
			enemies.append_array(group.units)
	var shooters := {}
	for reply in replies:
		for shot in reply.actions:
			if not Lead._normal_shot(shot):
				continue
			var found := TurnExecutionCore.find_unit_by_id(state, shot.unit_id)
			if found.is_empty() or found.group.name == side:
				continue
			var cell := Escape._cell(found.unit.cell)
			shooters[cell] = shooters.get(cell, 0) + 1
	if shooters.is_empty():
		# The reply beam can omit all stationary attacks. Keep a direct
		# stun against a visible ranged threat available for evaluation.
		for enemy in enemies:
			if enemy.health > 0 and _armed(enemy):
				shooters[Escape._cell(enemy.cell)] = 1
	if shooters.is_empty():
		return own

	var danger := Escape._threats(state, enemies, replies)
	var units := {}
	var legal := {}
	for unit in PureStatePlans._find_group(state, side).units:
		units[unit.unit_id] = unit
	var lead := _dodge_source(own, units, danger)
	var orders: Array = lead.actions.duplicate()
	for i in orders.size():
		var old: Dictionary = orders[i]
		var unit: Dictionary = units[old.unit_id]
		if not Escape._moves(old) or Escape._worst_damage(danger, unit, old) == 0:
			continue
		legal[unit.unit_id] = PureStateLegalActions.get_legal_actions(state, unit.unit_id)
		var best := -INF
		for move in legal[unit.unit_id]:
			if not Escape._moves(move) and move.action_key not in PureStatePlans.REST_ACTION_KEYS:
				continue
			if Escape._worst_damage(danger, unit, move) > 0:
				continue
			var score := Escape._score(state, side, unit, move)
			if score > best:
				orders[i] = move
				best = score
		if orders[i] != old:
			break

	# With no dodge, only spend a row on a direct stun. A
	# surviving shooter can trade damage for the stun.
	var dodged: bool = orders != lead.actions
	var best_rank := Vector2i.ZERO
	var gunner := -1
	var counter := {}
	for i in orders.size():
		var unit: Dictionary = units[orders[i].unit_id]
		if not _armed(unit):
			continue
		if not legal.has(unit.unit_id):
			legal[unit.unit_id] = PureStateLegalActions.get_legal_actions(state, unit.unit_id)
		for shot in legal[unit.unit_id]:
			if not Lead._normal_shot(shot):
				continue
			var stun: int = Actions.get_action_config(shot.action_key).get("stun_duration", 0)
			if not dodged and stun == 0:
				continue
			var cells := Footprint.estimate(state, [shot])
			var votes := 0
			for cell in cells:
				votes += shooters.get(cell, 0)
			var rank := Vector2i(stun, votes)
			if votes == 0 or rank <= best_rank:
				continue
			var incoming := Escape._worst_damage(danger, unit, shot)
			if incoming >= unit.health or (incoming > 0 and stun == 0):
				continue
			best_rank = rank
			gunner = i
			counter = shot
	if gunner >= 0:
		orders[gunner] = counter
	if own.any(func(row): return row.actions == orders):
		return own

	var score := float(lead.proposal_score)
	var progress := 0
	for i in orders.size():
		var unit: Dictionary = units[orders[i].unit_id]
		progress += PureStatePlans._objective_progress_for_action(state, side, unit, orders[i])
		if orders[i] != lead.actions[i]:
			score += Escape._score(state, side, unit, orders[i]) - Escape._score(state, side, unit, lead.actions[i])
	# Earlier revisions may omit progress metadata. Check the actual orders
	# before dropping the only plan that closes on Command.
	var advancing := []
	if progress <= 0:
		for index in own.size():
			var gain := 0
			for order in own[index].actions:
				gain += PureStatePlans._objective_progress_for_action(state, side, units[order.unit_id], order)
			if gain > 0:
				advancing.append(index)
	# Preserve incumbent, penultimate pursuit and conditioned responses.
	for slot in range(own.size() - 1, 0, -1):
		if slot == own.size() - 2 or own[slot].get("counter_conditioned", false):
			continue
		if advancing.size() == 1 and advancing.front() == slot:
			continue
		var result := own.duplicate()
		result[slot] = {
			"actions": orders, "proposal_score": score, "objective_progress": progress,
			"intent": PureStatePlanIntents.classify_plan(state, side, orders),
		}
		return result
	return own


## A single sidestep cannot protect two units caught in the same volley.
## Keep the original lead unless a modeled reply can hit multiple units.
static func _dodge_source(own: Array, units: Dictionary, danger: Array) -> Dictionary:
	var best: Dictionary = own.front()
	var best_loss := INF
	for index in own.size():
		var row: Dictionary = own[index]
		var worst := 0
		var multi_hit := false
		for volley in danger:
			var loss := 0
			var hits := 0
			for action in row.actions:
				var unit: Dictionary = units[action.unit_id]
				var damage := Escape._worst_damage([volley], unit, action)
				if damage > 0:
					hits += 1
					loss += mini(unit.health, damage) + int(damage >= unit.health)
			multi_hit = multi_hit or hits > 1
			worst = maxi(worst, loss)
		if index == 0 and not multi_hit:
			return row
		if worst < best_loss or (worst == best_loss and row.proposal_score > best.proposal_score):
			best_loss = worst
			best = row
	return best


static func _armed(unit: Dictionary) -> bool:
	var definition := TurnExecutionCore.get_unit_def(unit.def_path)
	return definition.ability_action_keys.any(func(key): return Actions.get_action_config(key).get("damage", 0) > 0)
