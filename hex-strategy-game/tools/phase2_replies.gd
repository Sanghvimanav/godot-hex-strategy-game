extends "res://tools/economy_transfer.gd"
## Private, supervised one-turn comparison on verified training-catalogue views.
const ARMS := ["handwritten", "learned"]


# Restore integer IDs, coordinates and counters after JSON transport.
static func _restore(value):
	if value is Array:
		return value.map(_restore)
	if value is Dictionary:
		var result := {}
		for key in value:
			result[key] = _restore(value[key])
		return result
	return int(value) if value is float and value == int(value) else value


static func _feature(view: Dictionary, order: Dictionary) -> String:
	var actor := TurnExecutionCore.find_unit_by_id(view, order.unit_id)
	if actor.is_empty():
		return ""
	var cell: Array = actor.unit.cell
	var home: Array = view.command_hexes[view.observer_group]
	var distance := HexGrid.hex_distance(cell[0], cell[1], home[0], home[1])
	var endpoint: Array = order.end_point
	var progress := distance - HexGrid.hex_distance(endpoint[0], endpoint[1], home[0], home[1])
	var intent := PureStatePlanIntents.classify_action(view, actor.group.name, actor.unit, order)
	return "%d/%d/%s/%d/%s/%s/%d" % [actor.unit.max_health, actor.unit.max_energy,
		distance <= 2, mini(3, actor.unit.energy), order.action_key, intent, progress]


static func _fit(events: Array) -> Dictionary:
	var counts := {}
	for event in events:
		for i in 2:
			var view: Dictionary = event[SIDES[i]].state
			for order in event[SIDES[1-i]].played:
				var key := _feature(view, order)
				if key != "":
					counts[key] = counts.get(key, 0) + 1
	return counts


static func _rank(view: Dictionary, pool: Array, width: int, counts: Dictionary) -> Array:
	# All plans cover the same actors. Context denominators cancel in log space.
	var scores := []
	for plan in pool:
		var score := 0.0
		for order in plan.actions:
			score += log(1.0 + counts.get(_feature(view, order), 0))
		scores.append(score)
	var indices := range(pool.size())
	indices.sort_custom(func(a, b): return a < b if scores[a] == scores[b] else scores[a] > scores[b])
	return indices.slice(0, width)


static func _predict(view: Dictionary, side: String, other: String, model: Dictionary) -> Dictionary:
	var settings := GameplayAI.handwritten_settings(8, 2, 8, 2)
	settings.audit_proposal_replies = true
	if not model.is_empty():
		settings.reply_ranker = _rank.bind(model)
	var started := Time.get_ticks_usec()
	var stop := func(): return Time.get_ticks_usec() - started >= Arena.EXPERT_MS * 1000
	var choice := GameplayAI.choose_actions(view, side, other, settings, stop)
	var elapsed := Time.get_ticks_usec() - started
	if not choice.valid or stop.call():
		return {}
	return {"actions": choice.actions, "replies": choice.diagnostics.audit_replies,
		"simulations": choice.diagnostics.simulations_run, "usec": elapsed}


func evaluate(request: Dictionary, _output_path := "") -> Dictionary:
	var model := _fit(_restore(request.train))
	if model.is_empty() or request.held.is_empty():
		return {}
	var report := {"terran": {}, "zerg": {}}
	var decisions := []
	for event in _restore(request.held):
		for i in 2:
			var side: String = SIDES[i]
			var other: String = SIDES[1-i]
			var view: Dictionary = event[side].state
			var pair := {}
			for arm in ARMS:
				pair[arm] = _predict(view, side, other, model if arm == "learned" else {})
				if pair[arm].is_empty():
					return {}
			_score(report[side], view, event[other].played, pair, _board(event), side, other)
			decisions.append(pair)
	return {"model": model, "decisions": decisions, "report": report}


static func _same(a: Array, b: Array) -> bool:
	return a.size() == b.size() and a.all(func(order): return order in b)


static func _score(groups: Dictionary, view: Dictionary, labels: Array, pair: Dictionary,
		world: Dictionary, side: String, other: String) -> void:
	var visible := {}
	for order in labels:
		if not TurnExecutionCore.find_unit_by_id(view, order.unit_id).is_empty():
			visible[order.unit_id] = PureStateLegalActions.get_legal_actions(view, order.unit_id)
	var visibility := "none" if visible.is_empty() else ("full" if visible.size() == labels.size() else "partial")
	if not groups.has(visibility):
		var fresh := {"decisions": 0, "visible_orders": 0, "hidden_orders": 0,
			"changed_choices": 0, "changed_replies": 0}
		for arm in ARMS:
			fresh[arm] = {"covered": 0, "joint_hits": 0, "nll": 0.0, "mean_nll": null,
				"simulations": 0, "usec": 0, "audits": 0, "missed_danger": 0, "losses": 0,
				"command_threats": 0, "casualty_turns": 0}
		groups[visibility] = fresh
	var bucket: Dictionary = groups[visibility]
	bucket.decisions += 1
	bucket.changed_choices += int(not _same(pair.handwritten.actions, pair.learned.actions))
	bucket.changed_replies += int(not _same(pair.handwritten.replies, pair.learned.replies))
	bucket.visible_orders += visible.size()
	bucket.hidden_orders += labels.size() - visible.size()
	for arm in ARMS:
		var stats: Dictionary = bucket[arm]
		var replies: Array = pair[arm].replies
		var hit := replies.any(func(plan): return _same(plan, labels))
		stats.joint_hits += int(hit)
		stats.usec += pair[arm].usec
		stats.simulations += pair[arm].simulations
		var resolved := PureStateSimulator.simulate_turn(world, {side: pair[arm].actions, other: labels})
		var loss: bool = resolved.outcome.winner == other
		var threatened: bool = not resolved.capture.occupants[other].is_empty()
		var own_loss := false
		for id in resolved.recording.died_ids:
			if TurnExecutionCore.find_unit_by_id(world, id).group.name == side:
				own_loss = true
		stats.audits += 1
		stats.losses += int(loss)
		stats.command_threats += int(threatened)
		stats.casualty_turns += int(own_loss)
		stats.missed_danger += int(not hit and (loss or threatened or own_loss))
		for order in labels:
			if not visible.has(order.unit_id):
				continue
			var hits := replies.filter(func(plan): return order in plan).size()
			stats.covered += int(hits > 0)
			# Reserve one bucket for an order outside the observer's legal menu.
			var uniform: float = 1.0 / (visible[order.unit_id].size() + 1)
			stats.nll -= log(0.9 * hits / replies.size() + 0.1 * uniform)
		if bucket.visible_orders:
			stats.mean_nll = stats.nll / bucket.visible_orders


# Post-decision audit only. Both own rosters together give the active tactical board.
static func _board(event: Dictionary) -> Dictionary:
	var world := {"groups": [], "tile_resources": {}, "hex_radius": event.terran.state.hex_radius,
		"command_hexes": event.terran.state.command_hexes}
	for side in SIDES:
		for group in event[side].state.groups:
			if group.name == side:
				world.groups.append(group)
	return world
