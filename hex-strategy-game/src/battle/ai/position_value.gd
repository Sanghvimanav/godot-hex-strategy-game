extends RefCounted
## L01. Score only a seat observation or its hypothetical successor.
const Reply = preload("res://src/battle/ai/c0_reply.gd")
const Neural = preload("res://src/battle/ai/c0_value.gd")
const FORMAT := "tactical_position_value_v1"


static func load_reply(descriptor: Dictionary) -> Dictionary:
	var model := _read(descriptor, 1048576)
	return model if Reply.valid(model) else {}


static func load_checkpoint(descriptor: Dictionary) -> Dictionary:
	var model := _read(descriptor, 262144)
	if model.get("format") in [Neural.FORMAT, Neural.FULL, Neural.MAP]:
		return model if Neural.valid(model) else {}
	return model if valid(model) else {}


static func _read(descriptor: Dictionary, limit: int) -> Dictionary:
	if not descriptor.get("path") is String or not descriptor.get("sha256") is String:
		return {}
	var file := FileAccess.open(descriptor.path, FileAccess.READ)
	if not file or file.get_length() > limit:
		return {}
	var raw := file.get_buffer(file.get_length())
	var hash := HashingContext.new()
	hash.start(HashingContext.HASH_SHA256)
	hash.update(raw)
	if hash.finish().hex_encode() != descriptor.sha256:
		return {}
	var model = JSON.parse_string(raw.get_string_from_utf8())
	return model if model is Dictionary else {}


static func valid(model: Dictionary) -> bool:
	if model.get("format") != FORMAT or not model.get("weights") is Array or model.weights.size() != 12:
		return false
	var source = model.get("train_sha256")
	if not source is String or source.length() != 64 or not source.is_valid_hex_number(false):
		return false
	for weight in model.weights:
		if typeof(weight) not in [TYPE_FLOAT, TYPE_INT] or not is_finite(weight) or absf(weight) > 1000:
			return false
	return true


static func predict(checkpoint: Dictionary, view: Dictionary) -> float:
	var side: String = view.get("observer_group", "")
	var neural: bool = checkpoint.get("format") in [Neural.FORMAT, Neural.FULL, Neural.MAP]
	if (not neural and not valid(checkpoint)) or side not in ["terran", "zerg"] or view.get("hex_radius", 0) <= 0:
		return -1.0
	if not view.get("groups") is Array or view.groups.size() != 2 or not view.get("command_hexes") is Dictionary:
		return -1.0
	for faction in ["terran", "zerg"]:
		if not view.command_hexes.has(faction) or faction not in [view.groups[0].name, view.groups[1].name]:
			return -1.0
	# A simulated enemy can move into fog. Reapply the canonical visibility rule.
	var seen := GameplayAI.new().observe(view, "value", 1, side)
	if neural:
		return Neural.predict(checkpoint, seen)
	var own := int(seen.groups[0].name != side)
	var span: float = 2.0 * seen.hex_radius
	var x := [1.0, float(side == "zerg")]
	for i in [own, 1-own]:
		var team: Dictionary = seen.groups[i]
		var goal: Array = seen.command_hexes[seen.groups[1-i].name]
		var home: Array = seen.command_hexes[team.name]
		var attack := span
		var defense := span
		var health := 0.0
		for u in team.units:
			health += u.health
			attack = minf(attack, HexGrid.hex_distance(u.cell[0], u.cell[1], goal[0], goal[1]))
			defense = minf(defense, HexGrid.hex_distance(u.cell[0], u.cell[1], home[0], home[1]))
		x.append_array([team.units.size()/3.0, health/9.0, attack/span, defense/span, float(attack == 0)])
	var logit := 0.0
	for i in x.size():
		logit += checkpoint.weights[i] * x[i]
	return 1.0 / (1.0 + exp(-logit))
