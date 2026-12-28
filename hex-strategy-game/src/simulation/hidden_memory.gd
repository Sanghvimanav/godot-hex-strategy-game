extends RefCounted
## Per-seat support sets for missing enemies. Call once per observation with
## the preceding turn's result. No hypothesized unit enters the game state.
## Cells are possibilities, not probabilities or guaranteed surviving units.


static func advance(view: Dictionary, previous: Dictionary) -> Dictionary:
	var side := str(view.get("observer_group", ""))
	var turn := int(view.get("turn_number", -1))
	if side.is_empty() or turn < 1 or not view.has("last_seen"):
		return {}
	# Mirror GameplayAI._player_view, including fog disabling with no sight.
	var visible := {}
	var present := {}
	for group in view.groups:
		for unit in group.units:
			if group.name != side:
				present[unit.unit_id] = true
			elif unit.get("is_active", true) and unit.health > 0:
				var definition := load(unit.def_path) as UnitDefinition
				HexGrid.add_sight(visible, unit.cell[0], unit.cell[1], definition.sight_range)
	if visible.is_empty():
		return {}

	# Public deployment knowledge is supplied by the caller, never inferred
	# from a generated map seed. A known roster need not reveal spawn cells.
	var radius := int(view.get("hex_radius", -1))
	var seeds := previous.duplicate()
	if turn == 1:
		seeds.clear()
		for unit in view.get("public_enemies", []):
			var spawn: Array = []
			if unit.has("cell"):
				spawn.append(Vector2i(unit.cell[0], unit.cell[1]))
			elif radius >= 0:
				spawn = HexGrid.get_hexes_in_range(0, 0, radius)
			seeds[int(unit.unit_id)] = {"age": 0, "cells": spawn, "unit": unit, "turn": 1}
	# Only a fresh sighting can restart a disproved track.
	for seen in view.last_seen.values():
		var unit: Dictionary = seen.unit
		if int(seen.turn) == turn - 1 and unit.health > 0:
			seeds[int(unit.unit_id)] = {"age": 0, "turn": turn - 1, "unit": unit,
				"cells": [Vector2i(unit.cell[0], unit.cell[1])]}

	var result := {}
	for id in seeds:
		if present.has(id):
			continue
		var prior: Dictionary = seeds[id]
		var unit: Dictionary = prior.unit
		var origins: Array = prior.cells
		var elapsed := turn - int(prior.get("turn", turn - 1))
		if elapsed < 0:
			continue
		for step in elapsed:
			var offsets := _offsets(unit, prior.age + step)
			var reachable := {}
			for origin in origins:
				for offset in offsets:
					var cell: Vector2i = origin + offset
					if radius < 0 or HexGrid.hex_distance(0, 0, cell.x, cell.y) <= radius:
						reachable[cell] = true
			origins = reachable.keys()
		var cells: Array[Vector2i] = []
		for cell in origins:
			if (radius < 0 or HexGrid.hex_distance(0, 0, cell.x, cell.y) <= radius) \
					and not visible.has(HexGrid.get_cell_key(cell.x, cell.y)):
				cells.append(cell)
		if not cells.is_empty():
			result[id] = {"age": prior.age + elapsed, "turn": turn, "unit": unit.duplicate(true), "cells": cells}
	return result


## Standing still includes firing and resting. Only the first step can
## depend on observed stun or energy. Later resources are unknown.
static func _offsets(unit: Dictionary, prior_age: int) -> Array[Vector2i]:
	var offsets: Array[Vector2i] = [Vector2i.ZERO]
	if prior_age == 0 and PureStateLegalActions._unit_has_active_stun(unit):
		return offsets
	var definition := load(unit.def_path) as UnitDefinition
	for key in definition.get_move_action_keys_resolved():
		var config := Actions.get_action_config(key)
		if config.get("type") not in TurnExecutionCore.MOVE_TYPES:
			continue
		if prior_age == 0 and config.get("energy_consumption", 0) > unit.get("energy", INF):
			continue
		for distance in range(config.min_range, config.max_range + 1):
			offsets.append_array(HexGrid.get_hexes_at_distance(0, 0, distance))
	return offsets
