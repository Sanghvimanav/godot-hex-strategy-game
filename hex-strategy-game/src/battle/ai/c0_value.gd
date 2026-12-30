extends RefCounted
## C0 projection restricted to occupied hexes. Call valid at checkpoint load.
const ProposalInputs = preload("res://src/battle/ai/proposal_inputs.gd")
const Spatial = preload("res://src/battle/ai/spatial_policy.gd")
const MAP := "c0_map_value_v1"
const FULL := "c0_spatial_value_v1"
const FORMAT := "c0_position_value_v1"


static func _layer(layer: Dictionary, prefix: String, width: int, count: int) -> bool:
	var matrix = layer.get(prefix + "weight")
	if not matrix is Array or matrix.size() != count or not Spatial._vector(layer.get(prefix + "bias"), count):
		return false
	for row in matrix:
		if not Spatial._vector(row, width):
			return false
	return true


static func valid(model: Dictionary) -> bool:
	if model.has("_encoder") or model.has("_weights"):
		return false
	if model.get("format") not in [FORMAT, FULL, MAP] or not model.get("project") is Dictionary or not model.get("head") is Dictionary:
		return false
	for key in ["policy_sha256", "train_sha256"]:
		var pin = model.get(key)
		if not pin is String or pin.length() != 64 or not pin.is_valid_hex_number(false) or pin.to_lower() != pin:
			return false
	if model.format in [FULL, MAP]:
		var weights = model.get("spatial")
		if not weights is Dictionary or weights.size() != 5 or not _layer(weights, "convs.0.", 84, 12) \
				or not _layer(weights, "convs.1.", 84, 12):
			return false
		var qkv = weights.get("qkv.weight")
		if not qkv is Array or qkv.size() != 36:
			return false
		for row in qkv:
			if not Spatial._vector(row, 40):
				return false
	if model.format == MAP:
		if not Spatial._vector(model.get("gate"), 14):
			return false
	elif model.has("gate"):
		return false
	var recipe = model.get("recipe")
	return recipe is Dictionary and recipe.size() == 4 and recipe.get("seed") == 225 \
		and recipe.get("updates") == 150 and recipe.get("rate") == .01 and recipe.get("decay") == .01 \
		and model.project.size() == 2 and model.head.size() == 4 and _layer(model.project, "", 28, 12) \
		and _layer(model.head, "0.", 60 if model.format == MAP else 48, 8) and _layer(model.head, "2.", 8, 1)


static func _affine(weights: Array, x: PackedFloat64Array, bias: float) -> float:
	for j in x.size():
		bias += weights[j] * x[j]
	return bias


static func predict(model: Dictionary, seen: Dictionary) -> float:
	if model.format in [FULL, MAP]:
		if not model.has("_encoder"):
			var weights: Dictionary = model.spatial.duplicate(true)
			for key in model.project:
				weights["project."+key] = model.project[key].duplicate(true)
			for key in weights:
				if key.ends_with(".weight"):
					for i in weights[key].size():
						weights[key][i] = PackedFloat64Array(weights[key][i])
			model._weights = weights
			model._encoder = Spatial.new()
		var caps := {}
		for group in seen.groups:
			for unit in group.units:
				caps[str(int(unit.unit_id))] = ProposalInputs.capability(unit)
		return _readout(model, model._encoder.value_features(seen, {"capabilities": caps}, model._weights, model.get("gate", [])))
	# The caller reapplies fog before this step. Occupied cells have both
	# unseen and empty flags cleared, even when units share a hex.
	var own := int(seen.groups[0].name != seen.observer_group)
	var home := Spatial._cell(seen.command_hexes[seen.observer_group])
	var goal := Spatial._cell(seen.command_hexes[seen.groups[1-own].name])
	var cells := {}
	for seat in 2:
		var group: Dictionary = seen.groups[own if seat == 0 else 1-own]
		for unit in group.units:
			var point := Spatial._cell(unit.cell)
			var x: PackedFloat64Array
			if cells.has(point):
				x = cells[point]
			else:
				x.resize(28)
				x[4] = float(point == home)
				x[5] = float(point == goal)
			x[2+seat] = 1.0
			var stats := Spatial._condition(unit, ProposalInputs.capability(unit))
			for j in stats.size():
				x[6+j] += stats[j]
			cells[point] = x

	var pooled := PackedFloat64Array()
	pooled.resize(48)
	for point: Vector2i in cells:
		var x: PackedFloat64Array = cells[point]
		var attack := 1.0 / (1.0 + HexGrid.hex_distance(point.x, point.y, goal.x, goal.y))
		var defend := 1.0 / (1.0 + HexGrid.hex_distance(point.x, point.y, home.x, home.y))
		for i in 12:
			var activation := maxf(0.0, _affine(model.project.weight[i], x, model.project.bias[i]))
			if x[2] > 0.0:
				pooled[i] += activation
				pooled[12+i] += activation * attack
			if x[3] > 0.0:
				pooled[24+i] += activation
				pooled[36+i] += activation * defend
	return _readout(model, pooled)


static func _readout(model: Dictionary, pooled: PackedFloat64Array) -> float:
	var head: Dictionary = model.head
	var logit: float = head["2.bias"][0]
	for i in 8:
		logit += head["2.weight"][0][i] * tanh(_affine(head["0.weight"][i], pooled, head["0.bias"][i]))
	return 1.0 / (1.0 + exp(-logit))
