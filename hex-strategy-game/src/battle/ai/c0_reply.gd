extends RefCounted
## Frozen C0 D classifier. Each actor's context is independent of candidate orders.
const Grid := preload("res://src/global/hex_grid.gd")
const KEYS := ["rest", "move_short", "attack_short", "rest_no_energy", "attack_ray",
	"recruit_people", "mine_crystal", "resupply_adjacent", "fast_move", "reload",
	"attack_hydralisk", "evolve_baneling", "evolve_hydralisk", "other"]


static func _matrix(rows, height: int, width: int) -> bool:
	if not rows is Array or rows.size() != height:
		return false
	for row in rows:
		if not row is Array or row.size() != width:
			return false
		for w in row:
			if typeof(w) not in [TYPE_FLOAT, TYPE_INT] or not is_finite(w) or absf(w) > 1000:
				return false
	return true


static func valid(model: Dictionary) -> bool:
	return model.get("format") == "c0_reply_v1" and _matrix(model.get("hidden"), 16, 11) \
		and _matrix(model.get("output"), 70, 17)


static func _distance(a: Array, b: Array) -> int:
	return Grid.hex_distance(a[0], a[1], b[0], b[1])


static func _predict(model: Dictionary, view: Dictionary, actor: Dictionary, own: Dictionary,
		enemy: Dictionary) -> Array:
	var nearest := 12
	for u in own.units:
		nearest = mini(nearest, _distance(actor.cell, u.cell))
	var x := [1.0, float(own.name == "zerg"), actor.health/4.0, actor.max_health/4.0,
		actor.energy/4.0, actor.max_energy/4.0,
		_distance(actor.cell, view.command_hexes[own.name])/12.0,
		_distance(actor.cell, view.command_hexes[enemy.name])/12.0,
		nearest/12.0, own.units.size()/5.0, enemy.units.size()/5.0]
	var hidden := [1.0]
	for row in model.hidden:
		hidden.append(tanh(_dot(row, x)))
	var logits := []
	for row in model.output:
		logits.append(_dot(row, hidden))
	return logits


static func _dot(row: Array, x: Array) -> float:
	var result := 0.0
	for i in row.size():
		result += row[i] * x[i]
	return result


static func rank(view: Dictionary, pool: Array, width: int, model: Dictionary, trace: Dictionary) -> Array:
	if not valid(model) or width <= 0 or width > pool.size():
		return []
	var i := int(view.groups[0].name != view.observer_group)
	var own: Dictionary = view.groups[i]
	var enemy: Dictionary = view.groups[1-i]
	var home: Array = view.command_hexes[own.name]
	var cells := {}
	for actor in enemy.units:
		cells[int(actor.unit_id)] = actor
	var predictions := {}
	var scores := []
	# The same roster appears in every plan so softmax denominators cancel.
	for plan in pool:
		var score := 0.0
		for order in plan.actions:
			var uid := int(order.unit_id)
			if not cells.has(uid):
				return []
			var actor: Dictionary = cells[uid]
			if not predictions.has(uid):
				predictions[uid] = _predict(model, view, actor, own, enemy)
				trace.evaluations += 1
				if trace.sample.is_empty():
					trace.sample = {"unit_id": uid, "logits": predictions[uid]}
			var key := KEYS.find(order.action_key)
			if key < 0:
				key = KEYS.size()-1
			var delta := _distance(actor.cell, home) - _distance(order.end_point, home)
			score += predictions[uid][5*key + clampi(delta+2, 0, 4)]
		scores.append(score)
	var indices := range(pool.size())
	indices.sort_custom(func(a, b): return a < b if scores[a] == scores[b] else scores[a] > scores[b])
	return indices.slice(0, width)
