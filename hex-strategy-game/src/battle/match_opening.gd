class_name MatchOpening
extends RefCounted
## Resolve deployment once. Scene rebuilds and planners receive detached copies.

var match_id: String
var instance_id: String
var _state: Dictionary


func _init(scenario: Dictionary, lobby_id := "local") -> void:
	match_id = lobby_id
	instance_id = Crypto.new().generate_random_bytes(16).hex_encode()
	var arena: Dictionary = scenario.get("arena_playtest", {})
	if arena.get("enabled", false):
		_state = arena.initial_state.duplicate(true)
		var first: Dictionary = scenario.groups[0]
		var second: Dictionary = scenario.groups[1]
		PureStateCommandHexRules.ensure_command_hexes(
			_state, second.name if first.get("ai", false) else first.name,
			first.name if first.get("ai", false) else second.name
		)
		return
	_state = {
		"turn": 1, "groups": [], "hex_radius": int(scenario.get("hex_radius", 5)),
		"tile_resources": scenario.get("tile_resources", {}).duplicate(true),
	}
	for key in ["command_hexes", "objectives"]:
		if scenario.has(key):
			_state[key] = scenario[key].duplicate(true)
	for tile in _state.tile_resources.values():
		if tile is Dictionary:
			tile.erase("resource_color")
	var used := {}
	for group in scenario.groups:
		for unit in group.units:
			if int(unit.get("unit_id", 0)) > 0:
				used[int(unit.unit_id)] = true

	var next_id := 1
	for spec in scenario.groups:
		var group := {
			"name": spec.name, "ai": spec.get("ai", false),
			"resources": spec.get("resources", {}).duplicate(true), "units": [],
		}
		_state.groups.append(group)
		var pool: Array = spec.get("cell_pool", []).duplicate() if scenario.get("randomize_positions", false) else []
		if pool.size() >= spec.units.size():
			pool.shuffle()
		for i in spec.units.size():
			var unit: Dictionary = spec.units[i]
			var definition := TurnExecutionCore.get_unit_def(unit.def_path)
			if definition.is_empty():
				continue
			var id := int(unit.get("unit_id", 0))
			if id <= 0:
				while used.has(next_id):
					next_id += 1
				id = next_id
				next_id += 1
			var cell = pool[i] if i < pool.size() else unit.get("cell", Vector2i.ZERO)
			var max_hp := int(unit.get("max_health", definition.max_health))
			var max_energy := int(unit.get("max_energy", definition.max_energy))
			var hp := clampi(int(unit.get("health", max_hp)), 0, max_hp)
			group.units.append({
				"unit_id": id, "def_path": unit.def_path, "cell": [int(cell[0]), int(cell[1])],
				"max_health": max_hp, "health": hp, "is_active": hp > 0,
				"max_energy": max_energy,
				"energy": clampi(int(unit.get("energy", definition.start_energy)), 0, max_energy),
				"effects": unit.get("effects", []).duplicate(true),
			})


func state() -> Dictionary:
	return _state.duplicate(true)
