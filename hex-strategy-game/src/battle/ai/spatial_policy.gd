extends RefCounted
## CPU counterpart of tools/spatial_policy.py. Keep all activations in doubles.
const FORMAT := "tactical_hex_v1"
const WIDTH := 12
const LAYERS := {
	"project": [28, WIDTH],
	"convs.0": [7 * WIDTH, WIDTH], "convs.1": [7 * WIDTH, WIDTH],
	"option.0": [4 * WIDTH + 18, 144], "option.2": [144, 104], "option.4": [104, 16],
	"head.0": [32, 16], "head.2": [16, 1],
}
const MECHANICS := ["min_range", "max_range", "damage", "energy_consumption",
	"stun_duration", "heal_amount", "recharge", "self_damage"]

var encoding_usec := 0
var _weights: Dictionary
var _embeddings := {}
var _value_cache := {}


static func _vector(values: Variant, size: int) -> bool:
	if not values is Array or values.size() != size:
		return false
	for value in values:
		if not value is float or not is_finite(value) or absf(value) > 1000:
			return false
	return true


static func prepare(model: Dictionary) -> bool:
	if not model.get("attention") is bool or model.get("dtype") != "float64" \
			or model.get("hex_layers") != 2 or model.get("hex_width") != WIDTH \
			or not model.get("weights") is Dictionary:
		return false
	var weights: Dictionary = model.weights
	var parameters := 0
	var layers := LAYERS.duplicate()
	if model.attention:
		layers["qkv"] = [WIDTH + 28, 3 * WIDTH]
	for name in layers:
		var shape: Array = layers[name]
		var matrix = weights.get(name + ".weight")
		if not matrix is Array or matrix.size() != shape[1]:
			return false
		for i in matrix.size():
			if not _vector(matrix[i], shape[0]):
				return false
			matrix[i] = PackedFloat64Array(matrix[i])
		parameters += shape[0] * shape[1]
		if name not in ["head.2", "qkv"]:
			if not _vector(weights.get(name + ".bias"), shape[1]):
				return false
			parameters += shape[1]
	return weights.size() == 2 * LAYERS.size() - 1 + int(model.attention) and parameters == model.get("parameters")


func _dense(name: String, x: PackedFloat64Array) -> PackedFloat64Array:
	var matrix: Array = _weights[name + ".weight"]
	var bias: Array = _weights.get(name + ".bias", [])
	var y := PackedFloat64Array()
	for i in matrix.size():
		var row: PackedFloat64Array = matrix[i]
		var value: float = bias[i] if bias else 0.0
		for j in x.size():
			value += row[j] * x[j]
		y.append(maxf(value, 0.0) if bias else value)
	return y


static func _ability(action: Dictionary) -> PackedFloat64Array:
	var area: Dictionary = action.get("area_of_effect", {})
	var values := PackedFloat64Array([int(action.type.ends_with("move")),
		int(action.type.begins_with("fast")), int(action.type.begins_with("slow")),
		int(action.get("pattern") == "self"), area.get("directions", []).size(), area.get("distance", 0)])
	for key in MECHANICS:
		values.append(action.get(key, 0))
	return values


static func _condition(unit: Dictionary, capability: Dictionary) -> PackedFloat64Array:
	var stats := PackedFloat64Array([unit.get("health", 0), unit.get("max_health", 0),
		unit.get("energy", 0), unit.get("max_energy", 0), capability.sight_range,
		int(unit.get("is_active", true)), 0, 0])
	stats.resize(22)
	for effect in unit.get("effects", []):
		if effect.kind == "Stun":
			stats[6] += effect.duration
		stats[7] += effect.get("params", {}).get("heal_per_turn", 0)
	for action in capability.actions.values():
		var values := _ability(action)
		for i in values.size():
			stats[8 + i] += values[i]
	return stats


static func _cell(point: Array) -> Vector2i:
	return Vector2i(point[0], point[1])


static func _board(view: Dictionary, inputs: Dictionary, sources: Dictionary) -> Dictionary:
	var visible := {}
	var own := {}
	var enemy := {}
	var stats := {}
	var side: String = view.observer_group
	for group in view.groups:
		for unit in group.units:
			var point := _cell(unit.cell)
			var capability: Dictionary = inputs.capabilities[str(int(unit.unit_id))]
			sources[unit.unit_id] = point
			var values := _condition(unit, capability)
			if stats.has(point):
				var previous: PackedFloat64Array = stats[point]
				for i in values.size():
					values[i] += previous[i]
			stats[point] = values
			if group.name == side:
				own[point] = true
				HexGrid.add_sight(visible, point.x, point.y, capability.sight_range)
			else:
				enemy[point] = true
	var home := _cell(view.command_hexes[side])
	var goal := _cell(view.command_hexes["zerg" if side == "terran" else "terran"])
	var board := {}
	var empty := PackedFloat64Array()
	empty.resize(22)
	for point in HexGrid.get_hexes_in_range(0, 0, view.hex_radius):
		var occupied := stats.has(point)
		var unseen := not occupied and not HexGrid.is_visible_cell(visible, HexGrid.get_cell_key(point.x, point.y))
		var values := PackedFloat64Array([int(unseen), int(not unseen and not occupied),
			int(own.has(point)), int(enemy.has(point)), int(point == home), int(point == goal)])
		values.append_array(stats.get(point, empty))
		board[point] = values
	return board


# A leaf readout needs only unit and Command cells. Compute their exact
# two-hop receptive fields and reuse identical inputs within this search.
func _leaf_dense(layer: String, x: PackedFloat64Array) -> PackedFloat64Array:
	var cache: Dictionary = _value_cache[layer]
	if not cache.has(x):
		if cache.size() >= 4096:
			cache.clear()
		cache[x] = _dense(layer, x)
	return cache[x]


func _convolve(board: Dictionary, focus: Dictionary = {}) -> Dictionary:
	var neighbors := focus.duplicate()
	for point in ([] if focus.size() == board.size() else focus.keys()):
		for direction in HexGrid.AXIAL_DIRECTIONS:
			if board.has(point + direction):
				neighbors[point + direction] = true
	var cells := {}
	for point in board:
		cells[point] = _dense("project", board[point]) if focus.is_empty() else _leaf_dense("project", board[point])
	var padding := PackedFloat64Array()
	padding.resize(WIDTH)
	for layer in ["convs.0", "convs.1"]:
		var output := {}
		var points := cells if focus.is_empty() else (focus if layer == "convs.1" else neighbors)
		for point in points:
			var x: PackedFloat64Array = cells[point].duplicate()
			for direction in HexGrid.AXIAL_DIRECTIONS:
				x.append_array(cells.get(point + direction, padding))
			output[point] = _dense(layer, x) if focus.is_empty() else _leaf_dense(layer, x)
		cells = output
	return cells


static func _pool(cells: Dictionary, points: Array) -> PackedFloat64Array:
	var values := PackedFloat64Array()
	values.resize(WIDTH)
	var count := 0
	for point in points:
		if cells.has(point):
			count += 1
			var x: PackedFloat64Array = cells[point]
			for i in WIDTH:
				values[i] += x[i]
	if count:
		for i in WIDTH:
			values[i] /= count
	return values


func _token(cells: Dictionary, point: Vector2i, role: int, stats: PackedFloat64Array) -> PackedFloat64Array:
	var x: PackedFloat64Array = cells[point].duplicate()
	x.append_array(PackedFloat64Array([point.x, point.y, int(role == 0), int(role == 1),
		int(role == 2), int(role == 3)]))
	x.append_array(stats)
	return _dense("qkv", x)


func _attend(view: Dictionary, inputs: Dictionary, cells: Dictionary, both := false) -> Dictionary:
	# Build only observed tokens. Keep co-located units and objectives distinct.
	var tokens: Array[PackedFloat64Array] = []
	var actors := {}
	for group in view.groups:
		var own: bool = group.name == view.observer_group
		for unit in group.units:
			if own or both:
				actors[unit.unit_id] = tokens.size()
			var capability: Dictionary = inputs.capabilities[str(int(unit.unit_id))]
			tokens.append(_token(cells, _cell(unit.cell), 0 if own else 1, _condition(unit, capability)))
	var empty := PackedFloat64Array()
	empty.resize(22)
	for side in view.command_hexes:
		var role := 2 if side == view.observer_group else 3
		tokens.append(_token(cells, _cell(view.command_hexes[side]), role, empty))

	var context := {}
	for uid in actors:
		var query := tokens[actors[uid]]
		var logits := PackedFloat64Array()
		var peak := -INF
		for token in tokens:
			var dot := 0.0
			for i in WIDTH:
				dot += query[i] * token[WIDTH + i]
			var logit := dot / sqrt(WIDTH)
			logits.append(logit)
			peak = maxf(peak, logit)
		var total := 0.0
		var values := PackedFloat64Array()
		values.resize(WIDTH)
		for j in tokens.size():
			var weight := exp(logits[j] - peak)
			total += weight
			for i in WIDTH:
				values[i] += weight * tokens[j][2 * WIDTH + i]
		for i in WIDTH:
			values[i] /= total
		context[uid] = values
	return context


func value_features(view: Dictionary, inputs: Dictionary, weights: Dictionary, gate: Array = []) -> PackedFloat64Array:
	if _value_cache.is_empty():
		_weights = weights
		_value_cache = {"project": {}, "convs.0": {}, "convs.1": {}}
	var sources := {}
	var board := _board(view, inputs, sources)
	var focus := {}
	for point in sources.values():
		focus[point] = true
	for cell in view.command_hexes.values():
		focus[_cell(cell)] = true
	var cells := _convolve(board, focus if gate.is_empty() else board)
	var context := _attend(view, inputs, cells, true)
	var pooled := PackedFloat64Array()
	pooled.resize(4 * WIDTH)
	for group in view.groups:
		var offset := 0 if group.name == view.observer_group else 2 * WIDTH
		var target := _cell(view.command_hexes["zerg" if group.name == "terran" else "terran"])
		for unit in group.units:
			var point: Vector2i = sources[unit.unit_id]
			var proximity := 1.0 / (1.0 + HexGrid.hex_distance(point.x, point.y, target.x, target.y))
			for i in WIDTH:
				var activation: float = cells[point][i] + context[unit.unit_id][i]
				pooled[offset+i] += activation
				pooled[offset+WIDTH+i] += proximity * activation
	if not gate.is_empty():
		pooled.append_array(_map_summary(view, cells, gate))
	return pooled


# Normalize over all real cells, including empty and fogged approach lanes.
static func _map_summary(view: Dictionary, cells: Dictionary, gate: Array) -> PackedFloat64Array:
	var home := _cell(view.command_hexes[view.observer_group])
	var goal := _cell(view.command_hexes["zerg" if view.observer_group == "terran" else "terran"])
	var span: float = 2.0 * view.hex_radius
	var peak := -INF
	var logits := PackedFloat64Array()
	for point: Vector2i in cells:
		var x: PackedFloat64Array = cells[point]
		var score := 0.0
		for i in WIDTH:
			score += gate[i] * x[i]
		score += gate[WIDTH] * HexGrid.hex_distance(point.x, point.y, home.x, home.y) / span
		score += gate[WIDTH+1] * HexGrid.hex_distance(point.x, point.y, goal.x, goal.y) / span
		logits.append(score)
		peak = maxf(peak, score)
	var summary := PackedFloat64Array()
	summary.resize(WIDTH)
	var total := 0.0
	var j := 0
	for point in cells:
		var weight := exp(logits[j] - peak)
		j += 1
		total += weight
		var x: PackedFloat64Array = cells[point]
		for i in WIDTH:
			summary[i] += weight * x[i]
	for i in WIDTH:
		summary[i] /= total
	return summary


func embed(view: Dictionary, inputs: Dictionary, model: Dictionary) -> void:
	_weights = model.weights
	var start := Time.get_ticks_usec()
	var sources := {}
	var board := _board(view, inputs, sources)
	encoding_usec = Time.get_ticks_usec() - start
	var cells := _convolve(board)
	var context := _attend(view, inputs, cells) if model.attention else {}
	for order in inputs.legal_actions:
		var source: Vector2i = sources[order.unit_id]
		var target := _cell(order.end_point)
		var action: Dictionary = inputs.capabilities[str(int(order.unit_id))].actions[order.action_key]
		var area := HexGrid.get_aoe_tiles(source, target, action.get("area_of_effect", {}))
		area = area.filter(func(point): return cells.has(point))
		var x: PackedFloat64Array = cells[source].duplicate()
		if model.attention:
			var residual: PackedFloat64Array = context[order.unit_id]
			for i in WIDTH:
				x[i] += residual[i]
		x.append_array(cells[target])
		x.append_array(_pool(cells, order.path.map(_cell)))
		x.append_array(_pool(cells, area))
		x.append_array(_ability(action))
		x.append_array(PackedFloat64Array([order.path.size(), area.size(), target.x, target.y]))
		for layer in ["option.0", "option.2", "option.4"]:
			x = _dense(layer, x)
		_embeddings[order] = x


func score(order: Dictionary, team: Dictionary, trace: Variant) -> float:
	var x: PackedFloat64Array = _embeddings[order].duplicate()
	x.resize(32)
	for uid in team:
		if uid != order.unit_id:
			var other: PackedFloat64Array = _embeddings[team[uid]]
			for i in other.size():
				x[16 + i] += other[i]
	var value := _dense("head.2", _dense("head.0", x))[0]
	if trace != null:
		trace.append({"features": Array(x), "score": value})
	return value
