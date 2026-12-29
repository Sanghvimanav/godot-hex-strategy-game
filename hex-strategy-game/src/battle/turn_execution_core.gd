extends RefCounted
class_name TurnExecutionCore
## Shared turn execution logic for single-player and multiplayer.
## Operates on dictionary game state. Server delegates here; client can use get_damage_cells_for_config for consistent targeting.

const MOVE_TYPES: Array[String] = ["fast move", "move", "slow move"]
const ABILITY_TYPES: Array[String] = ["fast ability", "ability", "slow ability"]
const SPAWN_TYPES: Array[String] = ["spawn"]
const CANCELLED_REASON_ELIMINATED_BEFORE_PHASE := "eliminated_before_phase"


static func find_unit_by_id(game_state: Dictionary, unit_id: int) -> Dictionary:
	for group in game_state.get("groups", []):
		for u in group.get("units", []):
			if u.get("unit_id", -1) == unit_id:
				return { "unit": u, "group": group }
	return {}


static func get_units_at_cell(game_state: Dictionary, cell: Vector2i) -> Array:
	var q := cell.x
	var r := cell.y
	var result: Array = []
	for group in game_state.get("groups", []):
		for u in group.get("units", []):
			if u.get("health", 0) > 0:
				var uc: Array = u.get("cell", [0, 0])
				if uc.size() >= 2 and int(uc[0]) == q and int(uc[1]) == r:
					result.append({ "unit": u, "group": group })
	return result


static func get_unit_def(def_path: String) -> Dictionary:
	var def: Resource = load(def_path) as Resource
	if def == null:
		return {}
	var move_keys = def.get("move_action_keys") if def else null
	if move_keys == null:
		return {}
	var ab_keys: Array
	var pass_keys = def.get("passive_action_keys")
	# Use resolved keys (includes default Rest) when def is UnitDefinition
	if def is UnitDefinition:
		move_keys = def.get_move_action_keys_resolved()
		ab_keys = def.get_ability_action_keys_resolved()
	else:
		ab_keys = def.get("ability_action_keys") if def.get("ability_action_keys") != null else []
	var max_h = def.get("max_health")
	var max_e = def.get("max_energy")
	var start_e = def.get("start_energy")
	return {
		move_action_keys = move_keys,
		ability_action_keys = ab_keys,
		passive_action_keys = pass_keys if pass_keys != null else [],
		max_health = int(max_h) if max_h != null and int(max_h) > 0 else 2,
		max_energy = int(max_e) if max_e != null else 0,
		start_energy = int(start_e) if start_e != null and start_e >= 0 else (int(max_e) if max_e != null else 0)
	}


static func _cell_q(v: Variant) -> int:
	if v is Array and v.size() >= 1:
		return int(v[0])
	if v is Vector2 or v is Vector2i:
		return int(v.x)
	return 0


static func _cell_r(v: Variant) -> int:
	if v is Array and v.size() >= 2:
		return int(v[1])
	if v is Vector2 or v is Vector2i:
		return int(v.y)
	return 0


## Returns list of cells (Vector2i) that an ability affects for damage. Shared by server and client.
## path_array: Array of [q,r] or Vector2; end_point: [q,r] or Vector2.
static func get_damage_cells_for_config(attacker_q: int, attacker_r: int, path_array: Array, end_point: Variant, config: Dictionary) -> Array:
	var pattern: String = config.get("pattern", "")
	if pattern == "self":
		return [Vector2i(attacker_q, attacker_r)]
	if pattern == "ray":
		var ep_q: int = _cell_q(end_point)
		var ep_r: int = _cell_r(end_point)
		var path_to_target: Array = HexGrid.build_path_to(attacker_q, attacker_r, ep_q, ep_r)
		var out: Array = []
		for p in path_to_target:
			out.append(Vector2i(int(p.x), int(p.y)))
		return out
	if pattern == "target":
		return [Vector2i(_cell_q(end_point), _cell_r(end_point))]
	if pattern == "area_adjacent":
		var out: Array = [Vector2i(attacker_q, attacker_r)]
		for d in HexGrid.AXIAL_DIRECTIONS:
			out.append(Vector2i(attacker_q + d.x, attacker_r + d.y))
		return out
	if pattern == "self_or_adjacent":
		# Support actions use absolute world end_point board coordinates.
		return [Vector2i(_cell_q(end_point), _cell_r(end_point))]
	var cells: Array = []
	for p in path_array:
		cells.append(Vector2i(_cell_q(p), _cell_r(p)))
	cells.append(Vector2i(_cell_q(end_point), _cell_r(end_point)))
	return cells


static func get_action_type(action_key: String) -> String:
	return Actions.get_action_type(action_key)

## Returns true if unit dict has an active Stun effect for this turn.
## Newly applied stuns are marked pending_first_tick and only activate next turn.
static func _unit_has_stun(unit_dict: Dictionary) -> bool:
	var effects: Array = unit_dict.get("effects", [])
	for e in effects:
		if not (e is Dictionary):
			continue
		if str(e.get("kind", "")) != "Stun":
			continue
		if int(e.get("duration", 0)) <= 0:
			continue
		if bool(e.get("pending_first_tick", false)):
			continue
		return true
	return false

## The first tick activates stun for the following full turn.
static func _apply_stun_effect(unit_dict: Dictionary, duration: int) -> void:
	if duration <= 0:
		return
	var effects: Array = unit_dict.get("effects", [])
	effects.append({
		"kind": "Stun",
		"duration": duration,
		"params": {},
		"pending_first_tick": true,
	})
	unit_dict["effects"] = effects

## Apply ongoing effects once at the end-of-turn checkpoint.
static func _tick_unit_effects(unit_dict: Dictionary, result: TurnResult) -> void:
	var effects: Array = unit_dict.get("effects", [])
	if effects.is_empty():
		return
	var next_effects: Array = []
	for raw_effect in effects:
		if not (raw_effect is Dictionary):
			continue
		var effect: Dictionary = raw_effect.duplicate(true)
		var duration: int = int(effect.get("duration", 0))
		if duration <= 0:
			continue
		if bool(effect.get("pending_first_tick", false)):
			if result != null:
				result.record_effect(unit_dict, effect, "activate")
			effect["pending_first_tick"] = false
			next_effects.append(effect)
			continue
		var kind: String = str(effect.get("kind", ""))
		var event_id := -1
		if result != null:
			event_id = result.record_effect(unit_dict, effect, "tick")
		if kind == "HealOverTime":
			var params: Dictionary = effect.get("params", {})
			var heal_per_turn: int = int(params.get("heal_per_turn", 0))
			if heal_per_turn > 0:
				var max_health: int = int(unit_dict.get("max_health", 2))
				var health_now: int = int(unit_dict.get("health", max_health))
				if result != null:
					result.record_effect_heal(event_id, unit_dict, heal_per_turn)
				unit_dict["health"] = mini(health_now + heal_per_turn, max_health)
		duration -= 1
		if duration > 0:
			effect["duration"] = duration
			next_effects.append(effect)
		elif result != null:
			effect["duration"] = 0
			result.record_effect(unit_dict, effect, "expire")
	unit_dict["effects"] = next_effects

static func _tick_all_effects(game_state: Dictionary, result: TurnResult) -> void:
	for group in game_state.get("groups", []):
		for unit in group.get("units", []):
			if int(unit.get("health", 0)) <= 0:
				continue
			if result == null or not unit.has("effects") or unit.effects.is_empty():
				_tick_unit_effects(unit, result)
				continue
			var change := result.unit_change(unit, group)
			change.before.effects = unit.effects.duplicate(true)
			_tick_unit_effects(unit, result)
			change.after.effects = unit.effects.duplicate(true)
			change.after.health = unit.health

## Depletes finite resource at cell if game_state has tile_resources.
## Supports value form: key -> int, and dictionary form: key -> { amount = int, ... }.
static func _deplete_tile_resource(game_state: Dictionary, cell: Variant, amount: int, result: TurnResult) -> int:
	if amount <= 0:
		return 0
	var tile_resources = game_state.get("tile_resources")
	if not (tile_resources is Dictionary):
		return 0
	var q: int = _cell_q(cell)
	var r: int = _cell_r(cell)
	var key := HexGrid.get_cell_key(q, r)
	if not tile_resources.has(key):
		return 0
	var entry = tile_resources[key]
	var current_amount: int = 0
	if entry is Dictionary:
		current_amount = int(entry.get("amount", entry.get("resource_amount", 0)))
	else:
		current_amount = int(entry)
	if current_amount <= 0:
		return 0
	var consumed: int = mini(current_amount, amount)
	var next_amount: int = current_amount - consumed
	if result != null:
		var changes: Dictionary = result.phases.back().tile_changes
		if not changes.has(key):
			changes[key] = {"before": entry.duplicate(true) if entry is Dictionary else entry}
	if entry is Dictionary:
		entry["amount"] = next_amount
		if entry.has("resource_amount"):
			entry["resource_amount"] = next_amount
		tile_resources[key] = entry
	else:
		tile_resources[key] = next_amount
	game_state["tile_resources"] = tile_resources
	if result != null:
		result.phases.back().tile_changes[key]["after"] = entry.duplicate(true) if entry is Dictionary else next_amount
	return consumed

static func _extract_tile_resource(game_state: Dictionary, cell: Variant, amount: int, result: TurnResult) -> Dictionary:
	var tile_resources = game_state.get("tile_resources")
	if not (tile_resources is Dictionary):
		return { consumed = 0, resource_type = "" }
	var key := HexGrid.get_cell_key(_cell_q(cell), _cell_r(cell))
	var entry = tile_resources.get(key)
	var resource_type: String = ""
	if entry is Dictionary:
		resource_type = str(entry.get("resource_type", ""))
	var consumed: int = _deplete_tile_resource(game_state, cell, amount, result)
	return { consumed = consumed, resource_type = resource_type }

static func _get_tile_resource_entry(game_state: Dictionary, cell: Variant) -> Variant:
	var tile_resources = game_state.get("tile_resources", {})
	if not (tile_resources is Dictionary):
		return null
	var key := HexGrid.get_cell_key(_cell_q(cell), _cell_r(cell))
	if not tile_resources.has(key):
		return null
	return tile_resources[key]

static func _get_tile_resource_type(game_state: Dictionary, cell: Variant) -> String:
	var entry = _get_tile_resource_entry(game_state, cell)
	if entry is Dictionary:
		return str(entry.get("resource_type", ""))
	return ""

static func _resource_type_allowed(config: Dictionary, resource_type: String) -> bool:
	var allowed = config.get("allowed_resource_types", [])
	if not (allowed is Array) or allowed.is_empty():
		return true
	return resource_type in allowed

static func _add_group_resource(group: Dictionary, resource_type: String, amount: int) -> void:
	if amount <= 0:
		return
	var safe_type: String = resource_type if not resource_type.is_empty() else "resource"
	var resources = group.get("resources", {})
	if not (resources is Dictionary):
		resources = {}
	resources[safe_type] = int(resources.get(safe_type, 0)) + amount
	group["resources"] = resources

static func _consume_group_resources_for_spawn(group: Dictionary, config: Dictionary) -> void:
	var multi: Array = config.get("required_group_resources", [])
	if multi is Array and multi.size() > 0:
		for req in multi:
			if not (req is Dictionary):
				continue
			var rtype: String = str(req.get("type", ""))
			var ramt: int = int(req.get("amount", 0))
			if rtype.is_empty() or ramt <= 0:
				continue
			var resources = group.get("resources", {})
			if not (resources is Dictionary):
				resources = {}
			var current: int = int(resources.get(rtype, 0))
			resources[rtype] = maxi(0, current - ramt)
			group["resources"] = resources
		return
	var required_type: String = str(config.get("required_group_resource_type", ""))
	var required_amount: int = int(config.get("required_group_resource_amount", 0))
	if required_type.is_empty() or required_amount <= 0:
		return
	var resources = group.get("resources", {})
	if not (resources is Dictionary):
		resources = {}
	var current: int = int(resources.get(required_type, 0))
	resources[required_type] = maxi(0, current - required_amount)
	group["resources"] = resources

static func get_group_resource_amount(group: Dictionary, resource_type: String) -> int:
	if resource_type.is_empty():
		return 0
	var resources = group.get("resources", {})
	if not (resources is Dictionary):
		return 0
	return int(resources.get(resource_type, 0))

static func has_required_group_resources(group: Dictionary, config: Dictionary) -> bool:
	var multi: Array = config.get("required_group_resources", [])
	if multi is Array and multi.size() > 0:
		for req in multi:
			if not (req is Dictionary):
				continue
			var rtype: String = str(req.get("type", ""))
			var ramt: int = int(req.get("amount", 0))
			if rtype.is_empty() or ramt <= 0:
				continue
			if get_group_resource_amount(group, rtype) < ramt:
				return false
		return true
	var required_type: String = str(config.get("required_group_resource_type", ""))
	var required_amount: int = int(config.get("required_group_resource_amount", 0))
	if required_type.is_empty() or required_amount <= 0:
		return true
	return get_group_resource_amount(group, required_type) >= required_amount

static func _add_stat_delta(delta_by_id: Dictionary, unit_id: int, amount: int) -> void:
	if unit_id <= 0 or amount == 0:
		return
	delta_by_id[unit_id] = int(delta_by_id.get(unit_id, 0)) + amount

static func _apply_phase_stat_deltas(game_state: Dictionary, health_delta_by_id: Dictionary, energy_delta_by_id: Dictionary, recording: Dictionary, result: TurnResult) -> void:
	for uid in health_delta_by_id:
		var found = find_unit_by_id(game_state, int(uid))
		if found.is_empty():
			continue
		var unit: Dictionary = found.unit
		var max_h: int = int(unit.get("max_health", 2))
		var health_now: int = int(unit.get("health", max_h))
		var next_health: int = maxi(0, mini(max_h, health_now + int(health_delta_by_id[uid])))
		if result != null:
			var change := result.unit_change(unit, found.group)
			change.after.health = next_health
			if next_health <= 0:
				change.removed = true
				change.before.merge(unit.duplicate(true))
		unit["health"] = next_health
		if next_health <= 0 and int(uid) not in recording.died_ids:
			recording.died_ids.append(int(uid))
	for uid in energy_delta_by_id:
		var found = find_unit_by_id(game_state, int(uid))
		if found.is_empty():
			continue
		var unit: Dictionary = found.unit
		var max_e: int = int(unit.get("max_energy", 0))
		if max_e <= 0:
			continue
		var energy_now: int = int(unit.get("energy", 0))
		var next_energy: int = maxi(0, mini(max_e, energy_now + int(energy_delta_by_id[uid])))
		if result != null:
			var change := result.unit_change(unit, found.group)
			change.before.energy = energy_now
			change.after.energy = next_energy
		unit["energy"] = next_energy

static func _get_unit_display_name(unit: Dictionary) -> String:
	var def_path: String = str(unit.get("def_path", ""))
	if not def_path.is_empty():
		var def_res: Resource = load(def_path) as Resource
		if def_res != null:
			var resolved_name: String = str(def_res.get("name"))
			if not resolved_name.is_empty() and resolved_name != "Null":
				return resolved_name
	return "Unit"

static func _get_action_display_name(action_key: String, action_type: String) -> String:
	var config: Dictionary = Actions.get_action_config(action_key)
	if not config.is_empty():
		var display_name: String = str(config.get("name", ""))
		if not display_name.is_empty():
			return display_name
	if action_type in MOVE_TYPES:
		return "Move"
	return "Action"

static func _build_submitted_action_summary(game_state: Dictionary, player_actions: Dictionary) -> Dictionary:
	var actions_by_group: Dictionary = {}
	var submitted_by_id: Dictionary = {}
	var ordered_ids: Array = []
	var next_submission_id: int = 1
	for group in game_state.get("groups", []):
		var group_name: String = str(group.get("name", ""))
		var source_actions: Array = player_actions.get(group_name, [])
		var augmented_actions: Array = []
		for raw_action in source_actions:
			if not (raw_action is Dictionary):
				continue
			var action: Dictionary = raw_action.duplicate(true)
			var action_key: String = str(action.get("action_key", ""))
			var action_type: String = get_action_type(action_key)
			if action_type.is_empty():
				continue
			var unit_id: int = int(action.get("unit_id", -1))
			var unit_name: String = "Unit"
			var found = find_unit_by_id(game_state, unit_id)
			if not found.is_empty():
				unit_name = _get_unit_display_name(found.unit)
			var summary_entry: Dictionary = {
				"submission_id": next_submission_id,
				"unit_id": unit_id,
				"unit_name": unit_name,
				"action_key": action_key,
				"action_name": _get_action_display_name(action_key, action_type),
				"action_type": action_type,
				"cancelled": false,
			}
			submitted_by_id[next_submission_id] = summary_entry
			ordered_ids.append(next_submission_id)
			action["_summary_submission_id"] = next_submission_id
			augmented_actions.append(action)
			next_submission_id += 1
		actions_by_group[group_name] = augmented_actions
	return {
		"actions_by_group": actions_by_group,
		"submitted_by_id": submitted_by_id,
		"ordered_ids": ordered_ids,
	}

static func _mark_submitted_action_cancelled(submitted_by_id: Dictionary, submission_id: int, reason: String) -> void:
	if submission_id <= 0 or not submitted_by_id.has(submission_id):
		return
	var entry: Dictionary = submitted_by_id[submission_id]
	entry["cancelled"] = true
	entry["cancelled_reason"] = reason
	submitted_by_id[submission_id] = entry

static func _mark_submitted_action_executed(submitted_by_id: Dictionary, submission_id: int) -> void:
	if submission_id <= 0 or not submitted_by_id.has(submission_id):
		return
	var entry: Dictionary = submitted_by_id[submission_id]
	entry["cancelled"] = false
	entry.erase("cancelled_reason")
	submitted_by_id[submission_id] = entry

static func _finalize_submitted_action_summary(submitted_by_id: Dictionary, ordered_ids: Array) -> Array:
	var summary: Array = []
	for sid in ordered_ids:
		var submission_id: int = int(sid)
		if not submitted_by_id.has(submission_id):
			continue
		var entry: Dictionary = submitted_by_id[submission_id].duplicate(true)
		entry.erase("submission_id")
		summary.append(entry)
	return summary


static func _highest_id(state: Dictionary) -> int:
	var highest := 0
	for group in state.groups:
		for unit in group.units:
			highest = maxi(highest, int(unit.get("unit_id", 0)))
	return highest


## Keep generated IDs independent of hidden scenario IDs and leave space
## between planning turns, so a later sighting need not expose past births.
const SPAWN_ID_BASE := 1_000_001
const SPAWN_IDS_PER_TURN := 1_000


## Freeze disjoint sequences before the first roster change. Neither losing
## the highest ID nor another side spawning can change this side's next ID.
static func _spawn_ids(state: Dictionary) -> Dictionary:
	if not state.has("next_unit_ids"):
		var first := _highest_id(state) + 1
		if state.groups.size() > 1:
			first = maxi(first, SPAWN_ID_BASE)
			# Keep the side slots aligned even for custom high opening IDs.
			first += posmod(SPAWN_ID_BASE - first, state.groups.size())
		var ids := {}
		for group in state.groups:
			ids[group.name] = first + ids.size()
		state.next_unit_ids = ids
	return state.next_unit_ids


static func execute_turn(game_state: Dictionary, player_actions: Dictionary, result: TurnResult = null, legacy_ids := false) -> Dictionary:
	var recording: Dictionary = { actions = [], died_ids = [], summary = [] }
	var submitted_summary_meta: Dictionary = _build_submitted_action_summary(game_state, player_actions)
	var submitted_actions_by_group: Dictionary = submitted_summary_meta.get("actions_by_group", {})
	var submitted_by_id: Dictionary = submitted_summary_meta.get("submitted_by_id", {})
	var ordered_submission_ids: Array = submitted_summary_meta.get("ordered_ids", [])

	for action_type in Actions.ACTION_ORDER:
		if result != null:
			result.begin_phase(action_type)
		var entries: Array = []
		for group in game_state.get("groups", []):
			var gname: String = group.get("name", "")
			# Process all groups that have actions (SP includes AI; MP only has human groups)
			for action in submitted_actions_by_group.get(gname, []):
				var found = find_unit_by_id(game_state, action.get("unit_id", -1))
				if found.is_empty():
					continue
				if get_action_type(str(action.get("action_key", ""))) != action_type:
					continue
				entries.append({
					"unit": found.unit,
					"action": action,
					"group": group,
					"submission_id": int(action.get("_summary_submission_id", -1))
				})

		# Each unit's passive_action_keys become implicit actions in the appropriate ability phase.
		if action_type in ABILITY_TYPES:
			for group in game_state.get("groups", []):
				# Include AI groups for passive abilities (SP)
				for unit in group.get("units", []):
					if unit.get("health", 0) <= 0:
						continue
					if _unit_has_stun(unit):
						continue
					var def_path: String = unit.get("def_path", "")
					if def_path.is_empty():
						continue
					var def_dict: Dictionary = get_unit_def(def_path)
					var passive_keys: Array = def_dict.get("passive_action_keys", [])
					for pkey in passive_keys:
						var ptype: String = get_action_type(str(pkey))
						if ptype != action_type:
							continue
						var p_action: Dictionary = {
							"unit_id": unit.get("unit_id", -1),
							"action_key": pkey,
							"path": [],
							"end_point": [0, 0],
						}
						entries.append({ "unit": unit, "action": p_action, "group": group })

		if action_type in MOVE_TYPES:
			for entry in entries:
				var unit: Dictionary = entry.unit
				if unit.get("health", 0) <= 0:
					_mark_submitted_action_cancelled(submitted_by_id, int(entry.get("submission_id", -1)), CANCELLED_REASON_ELIMINATED_BEFORE_PHASE)
					continue
				if _unit_has_stun(unit):
					continue
				var action: Dictionary = entry.action
				var path: Array = action.get("path", []).duplicate()
				path.append(action.get("end_point", [0, 0]))
				if path.size() >= 2:
					var from_cell: Array = unit.get("cell", [0, 0]).duplicate()
					var target: Array = path[path.size() - 1]
					unit["cell"] = [int(target[0]), int(target[1])]
					if result != null:
						result.record_move(entry, from_cell, path)
					recording.actions.append({
						type = "move",
						movement_phase = action_type,
						unit_id = unit.get("unit_id", -1),
						from_cell = from_cell,
						path = path
					})
					_mark_submitted_action_executed(submitted_by_id, int(entry.get("submission_id", -1)))
		elif action_type in ABILITY_TYPES:
			# Process reload first, then extract, then attacks, then support.
			var reload_entries: Array = []
			var extract_entries: Array = []
			var attack_entries: Array = []
			var support_entries: Array = []
			var phase_health_delta_by_id: Dictionary = {}
			var phase_energy_delta_by_id: Dictionary = {}
			for entry in entries:
				var action_key: String = str(entry.action.get("action_key", ""))
				if action_key in ["reload", "recharge", "rest_no_energy"]:
					reload_entries.append(entry)
				elif action_key in ["extract_tile", "recruit_people", "consume", "mine_crystal"]:
					extract_entries.append(entry)
				elif action_key in ["heal_adjacent", "support_adjacent", "resupply_adjacent"]:
					support_entries.append(entry)
				else:
					attack_entries.append(entry)
			var ordered_entries: Array = reload_entries + extract_entries + attack_entries + support_entries
			for entry in ordered_entries:
				var unit: Dictionary = entry.unit
				if unit.get("health", 0) <= 0:
					_mark_submitted_action_cancelled(submitted_by_id, int(entry.get("submission_id", -1)), CANCELLED_REASON_ELIMINATED_BEFORE_PHASE)
					continue
				if _unit_has_stun(unit):
					continue
				var action: Dictionary = entry.action
				var config: Dictionary = Actions.get_action_config(str(action.get("action_key", "")))
				if config.is_empty():
					continue
				var unit_id: int = int(unit.get("unit_id", -1))
				var ec: int = int(config.get("energy_consumption", 0))
				if ec > 0 and unit.get("max_energy", 0) > 0:
					_add_stat_delta(phase_energy_delta_by_id, unit_id, -ec)
				elif ec < 0:
					_add_stat_delta(phase_energy_delta_by_id, unit_id, absi(ec))
				var action_key: String = str(action.get("action_key", ""))
				var uc: Array = unit.get("cell", [0, 0])
				var uq: int = int(uc[0])
				var ur: int = int(uc[1])
				if action_key in ["reload", "recharge", "rest_no_energy"]:
					if result != null:
						result.record_action(entry, uc, [uc])
					recording.actions.append({
						type = action_type,
						unit_id = unit.get("unit_id", -1),
						action_key = action.get("action_key", ""),
						ac = action
					})
					_mark_submitted_action_executed(submitted_by_id, int(entry.get("submission_id", -1)))
					continue
				if action_key in ["extract_tile", "recruit_people", "consume", "mine_crystal"]:
					var extract_amount: int = maxi(1, int(config.get("tile_resource_depletion", 1)))
					var unit_cell: Array = unit.get("cell", [0, 0])
					var tile_resource_type: String = _get_tile_resource_type(game_state, unit_cell)
					if not _resource_type_allowed(config, tile_resource_type):
						continue
					var extraction: Dictionary = _extract_tile_resource(game_state, unit_cell, extract_amount, result)
					var extraction_id := -1
					if result != null:
						extraction_id = result.record_action(entry, uc, [uc])
						result.phases.back().actions[extraction_id]["extraction"] = extraction
					var consumed: int = int(extraction.get("consumed", 0))
					var resource_type: String = str(extraction.get("resource_type", ""))
					if consumed > 0:
						var group_gain: int = int(config.get("group_resource_gain", consumed))
						var inventory: Dictionary
						if result != null:
							inventory = entry.group.get("resources", {}).duplicate(true)
						_add_group_resource(entry.group, resource_type, group_gain)
						if result != null:
							result.record_inventory(entry.group, inventory)
						var heal_amount: int = int(config.get("heal_amount", 0))
						if heal_amount > 0:
							_add_stat_delta(phase_health_delta_by_id, int(unit.get("unit_id", -1)), heal_amount)
							if result != null:
								result.record_hit(extraction_id, unit, "heal", heal_amount)
					recording.actions.append({
						type = action_type,
						unit_id = unit.get("unit_id", -1),
						action_key = action_key,
						cell = [int(unit_cell[0]), int(unit_cell[1])],
						resource_type = resource_type,
						amount = consumed
					})
					_mark_submitted_action_executed(submitted_by_id, int(entry.get("submission_id", -1)))
					continue
				var path_arr: Array = action.get("path", [])
				var end_pt = action.get("end_point", [0, 0])
				var target_cells: Array = get_damage_cells_for_config(uq, ur, path_arr, end_pt, config)
				var tile_resource_depletion: int = int(config.get("tile_resource_depletion", 0))
				if tile_resource_depletion > 0:
					for cell in target_cells:
						_deplete_tile_resource(game_state, cell, tile_resource_depletion, result)
				var action_id := -1
				var attacker_group_name: String = entry.group.get("name", "")
				if action_key in ["heal_adjacent", "support_adjacent", "resupply_adjacent"]:
					var heal_amount: int = int(config.get("heal_amount", 0))
					if result != null:
						action_id = result.record_targeted_action(entry, uc, target_cells, "ineffective_heal" if heal_amount > 0 else "")
					var recharge: int = int(config.get("recharge", 0))
					for cell in target_cells:
						for o in get_units_at_cell(game_state, cell):
							if o.group.get("name", "") != attacker_group_name:
								continue
							var target_u: Dictionary = o.unit
							if target_u.get("health", 0) <= 0:
								continue
							if heal_amount > 0:
								if result != null:
									result.record_hit(action_id, target_u, "heal", heal_amount)
								_add_stat_delta(phase_health_delta_by_id, int(target_u.get("unit_id", -1)), heal_amount)
							if recharge > 0 and target_u.get("max_energy", 0) > 0:
								_add_stat_delta(phase_energy_delta_by_id, int(target_u.get("unit_id", -1)), recharge)
				else:
					if config.has("area_of_effect"):
						var aoe_cells: Array = HexGrid.get_aoe_tiles(Vector2(uq, ur), Vector2(_cell_q(end_pt), _cell_r(end_pt)), config.area_of_effect)
						for c in aoe_cells:
							var v := Vector2i(int(c.x), int(c.y))
							if v not in target_cells:
								target_cells.append(v)
					if result != null and entry.has("submission_id"):
						action_id = result.record_targeted_action(entry, uc, target_cells)
					var damage_amount: int = int(config.get("damage", 1))
					var stun_duration: int = int(config.get("stun_duration", 0))
					for cell in target_cells:
						for o in get_units_at_cell(game_state, cell):
							if o.unit == unit:
								continue
							if o.group.get("name", "") == attacker_group_name:
								continue
							var uid: int = o.unit.get("unit_id", -1)
							if result != null:
								if action_id == -1:
									action_id = result.record_targeted_action(entry, uc, target_cells)
								result.record_hit(action_id, o.unit, "damage", damage_amount)
							_add_stat_delta(phase_health_delta_by_id, uid, -damage_amount)
							if stun_duration > 0:
								if result != null:
									var before: Dictionary = result.unit_change(o.unit, o.group).before
									if not before.has("effects") and o.unit.has("effects"):
										before.effects = o.unit.effects.duplicate(true)
								_apply_stun_effect(o.unit, stun_duration)
								if result != null:
									result.record_effect(o.unit, o.unit.effects.back(), "apply", action_id)
									result.unit_change(o.unit, o.group).after.effects = o.unit.effects.duplicate(true)
					if config.get("self_damage", false):
						var cost := int(config.get("self_damage_amount", 999))
						_add_stat_delta(phase_health_delta_by_id, unit_id, -cost)
						if result != null:
							if action_id == -1:
								action_id = result.record_targeted_action(entry, uc, target_cells)
							result.record_hit(action_id, unit, "self_damage", cost)
				recording.actions.append({
					type = action_type,
					unit_id = unit.get("unit_id", -1),
					action_key = action.get("action_key", ""),
					ac = action
				})
				_mark_submitted_action_executed(submitted_by_id, int(entry.get("submission_id", -1)))
			_apply_phase_stat_deltas(game_state, phase_health_delta_by_id, phase_energy_delta_by_id, recording, result)

		if action_type in SPAWN_TYPES:
			var phase_spawn_energy_delta_by_id: Dictionary = {}
			var phase_spawn_health_delta_by_id: Dictionary = {}
			for entry in entries:
				var unit: Dictionary = entry.unit
				if unit.get("health", 0) <= 0:
					_mark_submitted_action_cancelled(submitted_by_id, int(entry.get("submission_id", -1)), CANCELLED_REASON_ELIMINATED_BEFORE_PHASE)
					continue
				if _unit_has_stun(unit):
					continue
				var action: Dictionary = entry.action
				var config: Dictionary = Actions.get_action_config(str(action.get("action_key", "")))
				if config.is_empty():
					continue
				if not has_required_group_resources(entry.group, config):
					continue
				var spawn_path: String = str(config.get("spawn_unit", ""))
				if spawn_path.is_empty():
					continue
				var ec: int = int(config.get("energy_consumption", 0))
				if ec > 0 and unit.get("max_energy", 0) > 0:
					if unit.get("energy", 0) < ec:
						continue
					_add_stat_delta(phase_spawn_energy_delta_by_id, int(unit.get("unit_id", -1)), -ec)
				var spawn_self_dmg: int = int(config.get("spawn_self_damage_amount", 0))
				if spawn_self_dmg > 0:
					var unit_id: int = int(unit.get("unit_id", -1))
					if unit.get("health", 1) < spawn_self_dmg:
						continue  # Must have at least 3 HP to pay the cost
					_add_stat_delta(phase_spawn_health_delta_by_id, unit_id, -spawn_self_dmg)
				var def_dict: Dictionary = get_unit_def(spawn_path)
				if def_dict.is_empty():
					continue
				var uc: Array = unit.get("cell", [0, 0])
				var spawn_cell: Array
				if config.get("pattern", "") == "self_or_adjacent":
					var ep = action.get("end_point", uc)
					spawn_cell = [int(ep[0]) if ep is Array and ep.size() > 0 else int(uc[0]), int(ep[1]) if ep is Array and ep.size() > 1 else int(uc[1])]
				else:
					spawn_cell = [int(uc[0]), int(uc[1])]
				var new_id: int
				if legacy_ids:
					new_id = _highest_id(game_state) + 1
				else:
					var ids := _spawn_ids(game_state)
					new_id = ids[entry.group.name]
					var stride: int = game_state.groups.size()
					if stride > 1:
						var round_index := maxi(0, int(game_state.get("turn", 1)) - 1)
						var floor_id: int = SPAWN_ID_BASE + round_index * SPAWN_IDS_PER_TURN * stride
						new_id = maxi(new_id, floor_id + game_state.groups.find(entry.group))
					ids[entry.group.name] = new_id + stride
				var new_unit: Dictionary = {
					"unit_id": new_id,
					"def_path": spawn_path,
					"cell": spawn_cell.duplicate(),
					"health": def_dict.get("max_health", 2),
					"max_health": def_dict.get("max_health", 2),
					"energy": def_dict.get("start_energy", 0),
					"max_energy": def_dict.get("max_energy", 0),
					"is_active": true
				}
				entry.group.get("units", []).append(new_unit)
				var inventory: Dictionary
				if result != null:
					result.record_spawn(entry, new_unit, spawn_self_dmg)
					inventory = entry.group.get("resources", {}).duplicate(true)
				_consume_group_resources_for_spawn(entry.group, config)
				if result != null:
					result.record_inventory(entry.group, inventory)
				recording.actions.append({
					type = "spawn",
					unit_id = unit.get("unit_id", -1),
					action_key = action.get("action_key", ""),
					spawned_unit_id = new_id,
					spawn_path = spawn_path,
					cell = spawn_cell.duplicate()
				})
				_mark_submitted_action_executed(submitted_by_id, int(entry.get("submission_id", -1)))
			_apply_phase_stat_deltas(game_state, phase_spawn_health_delta_by_id, phase_spawn_energy_delta_by_id, recording, result)

	if not legacy_ids and not recording.died_ids.is_empty():
		_spawn_ids(game_state)
	if result != null and game_state.has("next_unit_ids"):
		result.phases.back()["next_unit_ids"] = game_state.next_unit_ids.duplicate()
	for group in game_state.get("groups", []):
		var units: Array = group.get("units", [])
		var died: Array = recording.get("died_ids", [])
		group["units"] = units.filter(func(u): return u.get("unit_id", -1) not in died)

	if result != null:
		result.begin_phase("end of turn")
		for order in submitted_by_id.values():
			if order.cancelled:
				result.record_cancellation(order)
	_tick_all_effects(game_state, result)
	recording["summary"] = _finalize_submitted_action_summary(submitted_by_id, ordered_submission_ids)

	return recording


static func check_win_condition(game_state: Dictionary) -> String:
	var alive_human: Array = []
	for group in game_state.get("groups", []):
		if group.get("ai", false):
			continue
		var has_alive: bool = false
		for u in group.get("units", []):
			if u.get("health", 0) > 0:
				has_alive = true
				break
		if has_alive:
			alive_human.append(group.get("name", ""))
	if alive_human.size() <= 1:
		return alive_human[0] if alive_human.size() == 1 else ""
	return ""
