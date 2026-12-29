extends RefCounted

const Footprint = preload("res://src/simulation/damage_footprint.gd")
const Guard = preload("res://src/simulation/fog_guard.gd")
const HIT_WEIGHT := 24.0
const MAX_BONUS := 48.0


## Use only modeled replies from the same observation. Normal abilities fire
## after fast and ordinary moves but before slow moves. Each row gets one vote.
static func _entrants(state: Dictionary, side: String, replies: Array) -> Dictionary:
	var targets := {}
	for reply in replies:
		for action in reply.actions:
			if Actions.get_action_type(action.action_key) not in ["fast move", "move"]:
				continue
			var found := TurnExecutionCore.find_unit_by_id(state, action.unit_id)
			if found.is_empty() or found.group.name == side or found.unit.health <= 0:
				continue
			var target := PureStatePlans._cell_from_variant(action.end_point, Vector2i.ZERO)
			if not targets.has(target):
				targets[target] = []
			targets[target].append(found.unit.health)
	return targets


static func _normal_shot(action: Dictionary) -> bool:
	var config := Actions.get_action_config(action.action_key)
	return config.get("type") == "ability" and config.get("damage", 0) > 0


## Credit stacks, but never reward damage beyond a projected entrant's HP.
static func _hits(damage: Dictionary, targets: Dictionary) -> int:
	var hits := 0
	for cell in damage:
		for health in targets.get(cell, []):
			hits += mini(health, damage[cell])
	return hits


## Preserve the incumbent and its companion orders. Spend at most one row
## on the highest marginal coverage available outside the pruned action beam.
static func revise(state: Dictionary, side: String, candidates: Array, replies: Array) -> Array:
	var slot := PureStatePlans._replacement_slot(candidates)
	if slot < 0:
		return candidates
	var targets := _entrants(state, side, replies)
	if targets.is_empty():
		return candidates
	var best: Dictionary = candidates[0]
	var seen := {}
	for row in candidates:
		seen[PureStatePlans._plan_signature(row.actions)] = true
	var max_hits := _hits(Footprint.estimate(state, best.actions.filter(_normal_shot)), targets)
	var replacement := {}
	for index in best.actions.size():
		var old: Dictionary = best.actions[index]
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		var companions: Array = best.actions.duplicate()
		companions.remove_at(index)
		var prior := Footprint.estimate(state, companions.filter(_normal_shot))
		for shot in PureStateLegalActions.get_legal_actions(state, old.unit_id):
			if not _normal_shot(shot):
				continue
			var damage := prior.duplicate()
			var extra := Footprint.estimate(state, [shot])
			for cell in extra:
				damage[cell] = damage.get(cell, 0) + extra[cell]
			var hits := _hits(damage, targets)
			if hits <= max_hits:
				continue
			var actions: Array = best.actions.duplicate()
			actions[index] = shot
			if seen.has(PureStatePlans._plan_signature(actions)):
				continue
			max_hits = hits
			var progress := PureStatePlans._objective_progress_for_action(state, side, unit, old)
			var score := float(best.proposal_score) - PureStatePlans._score_action(state, side, unit, old)
			score -= maxi(progress, 0) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT
			replacement = {
				"actions": actions,
				"proposal_score": score + PureStatePlans._score_action(state, side, unit, shot),
				"objective_progress": best.get("objective_progress", 0) - progress,
				"intent": PureStatePlanIntents.classify_plan(state, side, actions),
			}
	if replacement.is_empty():
		return candidates
	var result := candidates.duplicate()
	result[slot] = replacement
	return result


## A tied race can start beyond guard range. Require an observed rival at
## the same distance, no closer inferred danger and a retained advance.
static func shot_race(state: Dictionary, side: String, candidates: Array, replies: Array) -> Dictionary:
	var commands: Dictionary = state.get("command_hexes", {})
	if commands.size() != 2 or not commands.has(side):
		return {}
	var target := Vector2i.ZERO
	for owner in commands:
		if owner != side:
			target = PureStateCommandHexRules._cell_from_variant(commands[owner])
	var distance := 0
	var leaders := []
	for group in state.groups:
		if group.name != side:
			continue
		for unit in group.units:
			if unit.health <= 0:
				continue
			var steps := Guard._distance(unit.cell, target)
			if leaders.is_empty() or steps < distance:
				distance = steps
				leaders.clear()
			if steps == distance:
				leaders.append(unit.unit_id)
	if distance < 2 or leaders.is_empty():
		return {}
	var risk := Guard._risk(state, side, replies, true, distance + Guard.MEMORY_TURNS)
	if risk.is_empty() or risk.urgent or risk.nearest != distance:
		return {}
	var race := {"leaders": leaders, "target": target, "distance": distance}
	if not candidates.any(func(row): return _advances(row.actions, race)):
		return {}
	for group in state.groups:
		if group.name != side:
			for unit in group.units:
				if unit.health > 0 and Guard._distance(unit.cell, risk.home) == distance:
					return race
	return {}


static func _advances(actions: Array, race: Dictionary) -> bool:
	for order in actions:
		if order.unit_id in race.leaders and Actions.get_action_type(order.action_key) in TurnExecutionCore.MOVE_TYPES \
				and Guard._distance(order.end_point, race.target) < race.distance:
			return true
	return false


## A small common prior lets predicted hits matter even under worst-reply
## ranking. Actual damage, cancellations and outcomes still come from search.
static func adjust(state: Dictionary, side: String, actions: Array, replies: Array, breakdown: Dictionary, race: Dictionary = {}) -> Dictionary:
	if replies.is_empty() or not breakdown.get("valid", true) or breakdown.get("terminal", 0) != 0 \
			or breakdown.get("draw", false) or breakdown.get("termination_reason", "") != "":
		return breakdown
	var damage := Footprint.estimate(state, actions.filter(_normal_shot))
	if damage.is_empty():
		return breakdown
	var targets := _entrants(state, side, replies)
	var hits := _hits(damage, targets)
	# Keep companion damage and projected kills, including combined fire.
	# Actual combat outcomes are still scored by the simulator.
	if hits > 0 and not race.is_empty() and not _advances(actions, race):
		var others := Footprint.estimate(state, actions.filter(func(a): return _normal_shot(a) and a.unit_id not in race.leaders))
		for cell in damage:
			for hp in targets.get(cell, []):
				if damage[cell] < hp:
					hits -= damage[cell] - others.get(cell, 0)
	if hits == 0:
		return breakdown
	var result := breakdown.duplicate()
	result.lead_shot = minf(MAX_BONUS, HIT_WEIGHT * hits / replies.size())
	result.total += result.lead_shot
	return result
