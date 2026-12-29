extends RefCounted

const Footprint = preload("res://src/simulation/damage_footprint.gd")


## Retarget one order after freezing the own rows. Look beyond the pruned
## pool because attacks on currently empty hexes score poorly in that beam.
static func select(state: Dictionary, side: String, own: Array, replies: Array, _pool: Array) -> Array:
	if replies.size() != 4:
		return replies
	var targets := {}
	var protected_cells := {}
	for unit in PureStatePlans._find_group(state, side).units:
		if unit.health > 0:
			protected_cells[PureStatePlans._cell_from_variant(unit.cell, Vector2i.ZERO)] = true
	for command in state.get("command_hexes", {}).values():
		protected_cells[PureStatePlans._cell_from_variant(command, Vector2i.ZERO)] = true
	for plan in own:
		for action in plan.actions:
			if Actions.get_action_type(action.action_key) not in TurnExecutionCore.MOVE_TYPES:
				continue
			var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, action.unit_id).unit
			var cell := PureStatePlans._cell_from_variant(action.end_point, Vector2i.ZERO)
			# Count each projected entrant, including stacks and destinations
			# repeated across proposals. Prefer command entries and wounded units.
			var weight := 2 if unit.health == 1 else 1
			if action.end_point in state.get("command_hexes", {}).values():
				weight *= 4
			targets[cell] = targets.get(cell, 0) + weight
			protected_cells[cell] = true

	var damage := []
	for reply in replies:
		var hits := Footprint.estimate(state, reply.actions)
		damage.append(hits)
		for cell in hits:
			targets.erase(cell)
	if targets.is_empty():
		return replies

	var shots := {}
	var best_score := 0
	var best_slot := -1
	var replacement := {}
	# Keep the top reply and prefer editing later replies on ties.
	for i in range(replies.size() - 1, 0, -1):
		var reply: Dictionary = replies[i]
		for j in reply.actions.size():
			var old: Dictionary = reply.actions[j]
			var prior := Footprint.estimate(state, [old])
			# A companion's action can change the intent of a plan even
			# when this same movement or support order survives elsewhere.
			if prior.is_empty() and not replies.any(func(other): return other != reply and old in other.actions):
				continue
			var found := TurnExecutionCore.find_unit_by_id(state, old.unit_id)
			var enemy: String = found.group.name
			if enemy == side:
				continue
			var progress := PureStatePlans._objective_progress_for_action(state, enemy, found.unit, old)
			var total := int(reply.get("objective_progress", 0))
			if total > 0 and total - progress <= 0:
				if not replies.any(func(other): return other != reply and other.get("objective_progress", 0) > 0):
					continue
			if not shots.has(old.unit_id):
				shots[old.unit_id] = _shots(state, old.unit_id, targets)
			for shot in shots[old.unit_id]:
				if shot.score <= best_score:
					continue
				if not _preserves_coverage(damage, i, prior, shot.hits, protected_cells):
					continue
				best_score = shot.score
				best_slot = i
				var actions: Array = reply.actions.duplicate()
				actions[j] = shot.action
				var score := float(reply.get("proposal_score", 0.0)) - PureStatePlans._score_action(state, enemy, found.unit, old)
				score += PureStatePlans._score_action(state, enemy, found.unit, shot.action)
				replacement = {
					"actions": actions, "intent": PureStatePlanIntents.COMMIT,
					"proposal_score": score - maxi(progress, 0) * PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT,
					"objective_progress": total - progress,
				}
	if best_slot < 0:
		return replies
	var result := replies.duplicate()
	result[best_slot] = replacement
	return result


static func _shots(state: Dictionary, unit_id: int, targets: Dictionary) -> Array:
	var shots := []
	for action in PureStateLegalActions.get_legal_actions(state, unit_id):
		var hits := Footprint.estimate(state, [action])
		var score := 0
		for cell in hits:
			score += int(targets.get(cell, 0))
		if score > 0:
			shots.append({"action": action, "hits": hits, "score": score})
	return shots


## Do not weaken the strongest existing volley at any plausible target.
static func _preserves_coverage(damage: Array, slot: int, prior: Dictionary, hits: Dictionary, protected_cells: Dictionary) -> bool:
	for cell in prior:
		if not protected_cells.has(cell) or hits.get(cell, 0) >= prior[cell]:
			continue
		var covered := false
		for i in damage.size():
			if i != slot and damage[i].get(cell, 0) >= damage[slot][cell]:
				covered = true
				break
		if not covered:
			return false
	return true
