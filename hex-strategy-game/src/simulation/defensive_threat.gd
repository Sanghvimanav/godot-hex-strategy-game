extends RefCounted

const Escape = preload("res://src/simulation/safe_exit.gd")
const Forecast = preload("res://src/simulation/forecast_fire.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")
const LeadShot = preload("res://src/simulation/lead_shot.gd")


## After the own rows are final, add at most one common counter. Unlike
## ForecastFire, a covered cell can still warrant a stronger combined volley.
static func revise(state: Dictionary, side: String, own: Array, replies: Array) -> Array:
	if replies.size() < 2 or state.get("observer_group") != side or state.groups.size() != 2:
		return replies
	var enemy: String = state.groups[1 if state.groups[0].name == side else 0].name
	var targets := LeadShot._entrants(state, enemy, own)
	if targets.is_empty():
		return replies
	var protected_cells := targets.duplicate()
	for unit in PureStatePlans._find_group(state, side).units:
		if unit.health > 0:
			protected_cells[PureStatePlans._cell_from_variant(unit.cell, Vector2i.ZERO)] = true
	for cell in state.get("command_hexes", {}).values():
		protected_cells[PureStatePlans._cell_from_variant(cell, Vector2i.ZERO)] = true

	var damage := []
	var strongest := {}
	for reply in replies:
		var hits := Footprint.estimate(state, reply.actions.filter(LeadShot._normal_shot))
		damage.append(hits)
		for cell in hits:
			strongest[cell] = maxi(strongest.get(cell, 0), hits[cell])

	var intents := PureStatePlanIntents.count_intents(replies)
	var lead_targets := LeadShot._entrants(state, enemy, [own.front()])
	var shots := {}
	var best_gain := 0
	var slot := -1
	var result := replies
	for i in range(replies.size() - 1, 0, -1):
		var reply: Dictionary = replies[i]
		if reply.get("counter_conditioned", false):
			continue
		# A lone shooter can stand still and fire instead of idling. Preserve
		# its movement choices and only surrender a unique wait for a kill.
		var idle: bool = reply.intent == PureStatePlanIntents.HOLD and intents.get(reply.intent, 0) == 1 \
				and reply.actions.size() == 1 and reply.actions[0].action_key == "rest_no_energy"
		if not idle and reply.intent != PureStatePlanIntents.COMMIT and intents.get(reply.intent, 0) < 2:
			continue
		for j in reply.actions.size():
			var old: Dictionary = reply.actions[j]
			var found := TurnExecutionCore.find_unit_by_id(state, old.unit_id)
			if found.is_empty() or found.group.name != enemy:
				continue
			if old.action_key not in ["rest_no_energy", "reload", "recharge"] \
					and not LeadShot._normal_shot(old) and Actions.get_action_type(old.action_key) not in TurnExecutionCore.MOVE_TYPES:
				continue
			var progress := PureStatePlans._objective_progress_for_action(state, enemy, found.unit, old)
			var total := int(reply.get("objective_progress", 0))
			if total > 0 and total - progress <= 0 and not replies.any(
				func(other): return other != reply and other.get("objective_progress", 0) > 0
			):
				continue
			if not shots.has(old.unit_id):
				shots[old.unit_id] = _shots(state, old.unit_id, targets)
			var prior := Footprint.estimate(state, [old])
			for shot in shots[old.unit_id]:
				if idle and not shot.hits.keys().any(func(cell):
					return lead_targets.get(cell, []).any(func(hp): return hp <= shot.hits[cell])
				):
					continue
				var gain := _gain(targets, strongest, damage[i], prior, shot.hits)
				if gain <= best_gain or not Forecast._preserves_coverage(damage, i, prior, shot.hits, protected_cells):
					continue
				var orders: Array = reply.actions.duplicate()
				orders[j] = shot.action
				var score := float(reply.proposal_score) - PureStatePlans._score_action(state, enemy, found.unit, old)
				score -= maxi(progress, 0) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT
				best_gain = gain
				slot = i
				result = replies.duplicate()
				result[i] = {
					"actions": orders, "intent": PureStatePlanIntents.COMMIT,
					"objective_progress": total - progress,
					"proposal_score": score + PureStatePlans._score_action(state, enemy, found.unit, shot.action),
				}
	if slot >= 0 and result[slot].actions.size() > 1:
		_protect_companion(state, enemy, own, result, slot)
	elif slot < 0:
		# ForecastFire may already cover the advance, but only in a reply
		# that leaves a companion stationary in lethal fire.
		for i in range(replies.size() - 1, 0, -1):
			if replies[i].get("counter_conditioned", false) or replies[i].actions.size() < 2:
				continue
			if not damage[i].keys().any(func(cell): return lead_targets.has(cell)):
				continue
			var candidate := replies.duplicate()
			candidate[i] = replies[i].duplicate(true)
			_protect_companion(state, enemy, own, candidate, i)
			if candidate[i] != replies[i]:
				return candidate
	return result


## Only the revised reply owns a fresh action array. Avoid assuming the opponent
## must sacrifice a companion to take the shot. Never add hits across rows.
static func _protect_companion(state: Dictionary, enemy: String, own: Array, replies: Array, slot: int) -> void:
	var danger := {}
	for plan in own:
		var hits := Footprint.estimate(state, plan.actions.filter(LeadShot._normal_shot))
		for cell in hits:
			danger[cell] = maxi(danger.get(cell, 0), hits[cell])
	if danger.is_empty():
		return
	var reply: Dictionary = replies[slot]
	var sole_advance: bool = reply.get("objective_progress", 0) > 0 and not replies.any(
		func(other): return other != reply and other.get("objective_progress", 0) > 0
	)
	for i in reply.actions.size():
		var old: Dictionary = reply.actions[i]
		if not Escape._moves(old) and old.action_key not in ["rest_no_energy", "resupply_adjacent", "reload"]:
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		if not Escape._moves(old) and unit.cell in state.get("command_hexes", {}).values():
			continue
		if danger.get(Escape._landing(unit, old), 0) < unit.health:
			continue
		var remaining := int(reply.get("objective_progress", 0)) - PureStatePlans._objective_progress_for_action(state, enemy, unit, old)
		var best := -INF
		var replacement := {}
		for move in PureStateLegalActions.get_legal_actions(state, old.unit_id):
			if not Escape._moves(move) or danger.has(Escape._cell(move.end_point)):
				continue
			var progress := remaining + PureStatePlans._objective_progress_for_action(state, enemy, unit, move)
			if sole_advance and progress <= 0:
				continue
			var score := Escape._score(state, enemy, unit, move)
			if score > best:
				best = score
				replacement = move
				reply.objective_progress = progress
		if not replacement.is_empty():
			reply.actions[i] = replacement
			reply.proposal_score += best - Escape._score(state, enemy, unit, old)
			return


static func _shots(state: Dictionary, id: int, targets: Dictionary) -> Array:
	var shots := []
	for action in PureStateLegalActions.get_legal_actions(state, id):
		if LeadShot._normal_shot(action):
			var hits := Footprint.estimate(state, [action])
			if hits.keys().any(func(cell): return targets.has(cell)):
				shots.append({"action": action, "hits": hits})
	return shots


## Compare against the best single reply per cell. Never stack damage
## across mutually exclusive replies. Give lethal hits one extra vote.
static func _gain(targets: Dictionary, strongest: Dictionary, volley: Dictionary, prior: Dictionary, hits: Dictionary) -> int:
	var gain := 0
	for cell in hits:
		var before := int(strongest.get(cell, 0))
		var after := int(volley.get(cell, 0)) - int(prior.get(cell, 0)) + int(hits[cell])
		for hp in targets.get(cell, []):
			if hp > before and after > before:
				gain += mini(hp, after) - before + int(after >= hp)
	return gain
