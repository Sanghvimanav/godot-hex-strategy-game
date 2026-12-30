extends RefCounted
## Native CPU inference with one legal team decoder across checkpoint formats.
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")
const Spatial = preload("res://src/battle/ai/spatial_policy.gd")
const Tactical = preload("res://src/battle/ai/tactical_policy.gd")
const LINEAR := "tactical_orders_v1"
const SYNTHETIC := "synthetic_move_v1"


static func load_checkpoint(descriptor: Dictionary) -> Dictionary:
	if not descriptor.get("path") is String or not descriptor.get("sha256") is String:
		return {}
	var file := FileAccess.open(descriptor.path, FileAccess.READ)
	if not file or file.get_length() > 1048576:
		return {}
	var raw := file.get_buffer(file.get_length())
	var hash := HashingContext.new()
	hash.start(HashingContext.HASH_SHA256)
	hash.update(raw)
	if hash.finish().hex_encode() != descriptor.sha256:
		return {}
	var model = JSON.parse_string(raw.get_string_from_utf8())
	if not model is Dictionary or model.get("format") not in [LINEAR, SYNTHETIC, Spatial.FORMAT, Tactical.FORMAT]:
		return {}
	# The original Epoch 3 export predates explicit input versioning.
	if model.format == LINEAR and not model.has("input_schema"):
		model.input_schema = Inputs.SCHEMA
	if model.get("input_schema") != Inputs.SCHEMA:
		return {}
	for field in ["format", "input_schema", "epoch", "rows", "parent"]:
		if descriptor.has(field) and descriptor[field] != model.get(field):
			return {}
	if not model.get("plan_sha256") is String or model.plan_sha256.length() != 64 \
			or not model.plan_sha256.is_valid_hex_number(false) or not model.get("source_id") is String \
			or not model.get("datasets") is Dictionary or not model.datasets.has(model.source_id) \
			or not model.get("ancestry") is Array or not model.has("parent"):
		return {}
	for field in ["epoch", "rows"]:
		if not model.get(field) is float or model[field] < 1 or model[field] != floorf(model[field]):
			return {}
	if model.format == Spatial.FORMAT:
		for field in ["corpus_sha256", "train_ids_sha256"]:
			var identity = model.get(field)
			if not identity is String or identity.length() != 64 or not identity.is_valid_hex_number(false) \
					or descriptor.get(field, identity) != identity:
				return {}
		return model if Spatial.prepare(model) else {}
	if model.format == SYNTHETIC:
		return model if _valid_weight(model.get("move_bonus")) else {}
	if not model.get("weights") is Array:
		return {}
	if model.format == Tactical.FORMAT:
		if not Tactical.compatible(model, descriptor):
			return {}
	elif model.weights.size() != 19:
		return {}
	for weight in model.weights:
		if not _valid_weight(weight):
			return {}
	return model


static func resolve_checkpoint(descriptor: Dictionary) -> Dictionary:
	var model := load_checkpoint(descriptor)
	if model.is_empty():
		return {}
	return {"path": descriptor.path, "sha256": descriptor.sha256,
		"format": model.format, "input_schema": model.input_schema}


static func _valid_weight(weight: Variant) -> bool:
	return weight is float and is_finite(weight) and absf(weight) <= 1000


static func propose(view: Dictionary, inputs: Dictionary, model: Dictionary, trace: Variant = null, timing: Variant = null) -> Dictionary:
	var started := Time.get_ticks_usec()
	var scorer: Callable
	var spatial: Spatial
	var linear: LinearScorer
	match model.format:
		Spatial.FORMAT:
			spatial = Spatial.new()
			spatial.embed(view, inputs, model)
			scorer = spatial.score.bind(trace)
		SYNTHETIC:
			scorer = _move_score.bind(model.move_bonus, trace)
		_:
			linear = LinearScorer.new(view, inputs, model)
			scorer = linear.score.bind(trace)
	var choices := {}
	for action in inputs.legal_actions:
		if not choices.has(action.unit_id):
			choices[action.unit_id] = []
		choices[action.unit_id].append(action)
	var team := {}
	# Pick a complete team, then revisit every unit with teammates in place.
	for sweep in 2:
		for uid in choices:
			var best := -INF
			for option in choices[uid]:
				var score: float = scorer.call(option, team)
				if score > best:
					team[uid] = option
					best = score
	var total := 0.0
	for order in team.values():
		total += scorer.call(order, team)
	if timing != null and (spatial or (linear and linear.tactical)):
		var encoding := spatial.encoding_usec if spatial else linear.tactical.encoding_usec
		timing.encoding += encoding
		timing.inference = Time.get_ticks_usec() - started - encoding
	return {"format": model.format, "input_schema": model.input_schema,
		"actions": team.values(), "legal_count": inputs.legal_actions.size(), "score": total}


static func _move_score(order: Dictionary, _team: Dictionary, move_bonus: float, trace: Variant) -> float:
	var moving := int(not order.path.is_empty())
	var bonus := moving * move_bonus
	if trace != null:
		trace.append({"features": [moving], "score": bonus})
	return bonus


class LinearScorer:
	var view: Dictionary
	var inputs: Dictionary
	var weights: Array
	var tactical: Tactical
	var groups: Dictionary
	var enemy: Dictionary
	var home: Array
	var goal: Array

	func _init(observation: Dictionary, options: Dictionary, model: Dictionary):
		view = observation
		inputs = options
		weights = model.weights
		if model.format == Tactical.FORMAT:
			tactical = Tactical.new()
			groups = model.settings.groups
		var side: String = view.observer_group
		var own_index := int(view.groups[0].name != side)
		enemy = view.groups[1 - own_index]
		home = view.command_hexes[side]
		goal = view.command_hexes[enemy.name]

	func _distance(a: Array, b: Array) -> int:
		return HexGrid.hex_distance(a[0], a[1], b[0], b[1])

	func score(order: Dictionary, team: Dictionary, trace: Variant) -> float:
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(view, order.unit_id).unit
		var capabilities: Dictionary = inputs.capabilities[str(int(order.unit_id))]
		var action: Dictionary = capabilities.actions[order.action_key]
		var target: Array = order.end_point
		var move := int(not order.path.is_empty())
		var nearest := 12
		for visible in enemy.units:
			nearest = mini(nearest, _distance(target, visible.cell))
		var same := 0
		var adjacent := 0
		var overlap := 0
		for uid in team:
			if uid == order.unit_id:
				continue
			var distance := _distance(target, team[uid].end_point)
			same += int(distance == 0)
			adjacent += int(distance == 1)
			overlap += int(move == 1 and not team[uid].path.is_empty() and distance == 0)
		var features := [
			move, int(action.type.begins_with("fast")), action.get("max_range", 0),
			action.get("damage", 0), action.get("energy_consumption", 0),
			action.get("stun_duration", 0), action.get("recharge", 0),
			move * unit.health / 4.0, move * unit.energy / 4.0, move * capabilities.sight_range / 4.0,
			move * (_distance(unit.cell, goal) - _distance(target, goal)),
			move * (_distance(unit.cell, home) - _distance(target, home)),
			int(target == goal), int(target == home), int(nearest == 0), int(nearest == 1),
			same, adjacent, overlap,
		]
		if tactical:
			tactical.append_features(features, groups, view, inputs, order, team)
		var total := 0.0
		for index in features.size():
			total += features[index] * weights[index]
		if trace != null:
			trace.append({"features": features, "score": total})
		return total


# Use only the observer's visible roster. Reapply sight from the other
# side, without copying memories, hidden actors or either submitted plan.
static func rank_replies(view: Dictionary, pool: Array, width: int, model: Dictionary, trace: Dictionary) -> Array:
	var side := "zerg" if view.observer_group == "terran" else "terran"
	var proxy := GameplayAI.new().observe(view, "reply", 1, side)
	var inputs := Inputs.from_view(proxy)
	var net := Spatial.new()
	net.embed(proxy, inputs, model)
	var scores := []
	var teams := []
	for plan in pool:
		var team := {}
		for action in plan.actions:
			if not action in inputs.legal_actions or team.has(action.unit_id):
				return []
			team[action.unit_id] = action
		var total := 0.0
		for order in team.values():
			total += net.score(order, team, null)
		scores.append(total)
		teams.append(plan.actions)
		trace.evaluations += team.size()
	trace.sample = {"plans": teams, "scores": scores}
	var indices := range(pool.size())
	indices.sort_custom(func(a, b): return a < b if scores[a] == scores[b] else scores[a] > scores[b])
	return indices.slice(0, width)
