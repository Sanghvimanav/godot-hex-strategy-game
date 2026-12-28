extends RefCounted
## Fixed public Command formations. Zerg starts at the antipodes.
const IDENTITY := {"benchmark": "public_tactical_command", "map_profile": "tactical_six_v1", "arena_suite_version": 1}
const FAMILIES := ["contact", "column", "pincer", "echelon", "screen", "reserve"]
const CELLS := [
	[[1, 0], [2, -1], [2, 0]],
	[[2, 0], [3, 0], [4, 0]],
	[[2, -3], [1, 3], [3, 0]],
	[[1, 1], [3, -1], [5, -2]],
	[[3, -2], [3, 2], [2, 0]],
	[[1, -1], [2, 1], [5, 0]],
]
const UNITS := ["marine", "scout", "excavator", "zergling", "hydralisk", "shardling"]


static func opening(number: int) -> Dictionary:
	return from_cells(CELLS[number - 1])


static func from_cells(cells: Array) -> Dictionary:
	var occupied := []
	for cell in cells:
		if not cell is Array or cell.size() != 2 or occupied.has(cell):
			return {}
		for axis in cell:
			if not (axis is int or axis is float) or abs(axis) > 5 or axis != int(axis):
				return {}
		if cell[0] <= 0 or abs(cell[0] + cell[1]) > 5:
			return {}
		occupied.append(cell)
	var state := {"hex_radius": 6, "tile_resources": {}, "groups": []}
	for side in ["terran", "zerg"]:
		var group := {"name": side, "resources": {}, "units": []}
		for index in 3:
			var id: int = index + (0 if side == "terran" else 3)
			var path := "res://src/unit/definitions/%s.tres" % UNITS[id]
			var stats := TurnExecutionCore.get_unit_def(path)
			if stats.is_empty():
				return {}
			var cell := [int(cells[index][0]), int(cells[index][1])]
			group.units.append({
				"unit_id": id + 1, "def_path": path,
				"cell": cell.duplicate() if side == "terran" else [-cell[0], -cell[1]],
				"health": stats.max_health, "max_health": stats.max_health,
				"energy": stats.start_energy, "max_energy": stats.max_energy,
				"is_active": true, "effects": [],
			})
		state.groups.append(group)
	PureStateCommandHexRules.ensure_command_hexes(state, "terran", "zerg")
	for id in range(1, 7):
		for action in PureStateLegalActions.get_legal_actions(state, id):
			var key: String = action.action_key
			if key in ["mine_crystal", "recruit_people"] or key.begins_with("spawn") or key.begins_with("evolve"):
				return {}
	return state
