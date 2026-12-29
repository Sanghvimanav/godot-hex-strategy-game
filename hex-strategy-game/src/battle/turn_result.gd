extends RefCounted
class_name TurnResult
## Internal played-turn facts. Never send the unfiltered result to players.

const VERSION := 1
const MAX_JSON_INT := 9007199254740991

var match_id: String
var instance_id: String
var resolved_turn: int
var starting_state: Dictionary
var orders: Dictionary
var phases: Array[Dictionary] = []
var final_state: Dictionary
var capture: Dictionary
var outcome: Dictionary


## Derive committed losses from phase deltas. Seats still filter by observation.
func eliminated_ids() -> Array[int]:
	var ids: Array[int] = []
	for phase in phases:
		for uid in phase.unit_changes:
			if phase.unit_changes[uid].removed:
				ids.append(uid)
	return ids


func begin_phase(name: String) -> Dictionary:
	var phase := {"name": name, "actions": [], "cancellations": [], "hits": [], "totals": {}, "unit_changes": {},
		"group_changes": {}, "tile_changes": {}, "effects": []}
	phases.append(phase)
	return phase


## Action ids are local to a checkpoint. Submitted orders use the core's summary ids.
func record_action(entry: Dictionary, origin: Array, cells: Array) -> int:
	var actions: Array = phases.back().actions
	var action := {
		"action_id": actions.size(), "actor_id": entry.unit.unit_id,
		"action_key": entry.action.action_key, "origin": origin.duplicate(),
		"passive": not entry.has("submission_id"), "cells": cells,
	}
	if not action.passive:
		action["submission_id"] = entry.submission_id
	actions.append(action)
	return action.action_id


func record_targeted_action(entry: Dictionary, origin: Array, targets: Array, reason := "miss") -> int:
	var cells := []
	for target in targets:
		cells.append([target.x, target.y])
	var action_id := record_action(entry, origin, cells)
	if not reason.is_empty():
		phases.back().actions[action_id]["reason"] = reason
	return action_id


func record_hit(action_id: int, target: Dictionary, kind: String, amount: int) -> void:
	var phase: Dictionary = phases.back()
	_add_hit({"action_id": action_id, "source_id": phase.actions[action_id].actor_id}, target, kind, amount)
	var uid: int = target.unit_id
	# Attacks precede support. A full-health target can still benefit by offsetting damage.
	if kind == "damage" or (kind == "heal" and (
			target.health < target.get("max_health", 2) or phase.totals[uid].damage > 0)):
		phase.actions[action_id].erase("reason")


func _add_hit(hit: Dictionary, target: Dictionary, kind: String, amount: int) -> void:
	var phase: Dictionary = phases.back()
	var uid: int = target.unit_id
	hit.merge({"target_id": uid, "kind": kind, "cell": target.cell.duplicate(), "amount": amount})
	phase.hits.append(hit)
	if not phase.totals.has(uid):
		phase.totals[uid] = {"damage": 0, "healing": 0}
	phase.totals[uid]["healing" if kind == "heal" else "damage"] += amount


func record_effect(unit: Dictionary, effect: Dictionary, event: String, action_id := -1) -> int:
	var events: Array = phases.back().effects
	var item := {"target_id": unit.unit_id, "event": event, "kind": str(effect.get("kind", "")), "duration": int(effect.duration)}
	if action_id >= 0:
		item["action_id"] = action_id
	events.append(item)
	return events.size() - 1


func record_effect_heal(effect_id: int, unit: Dictionary, amount: int) -> void:
	_add_hit({"effect_id": effect_id}, unit, "heal", amount)


func record_cancellation(order: Dictionary) -> void:
	var cause_phase := ""
	for phase in phases:
		if phase.name == order.action_type:
			phase.cancellations.append({
				"submission_id": order.submission_id, "actor_id": order.unit_id,
				"action_key": order.action_key, "reason": order.cancelled_reason,
				"cause_phase": cause_phase,
			})
			return
		if phase.unit_changes.get(order.unit_id, {}).get("removed", false):
			cause_phase = phase.name


func unit_change(unit: Dictionary, group: Dictionary) -> Dictionary:
	var changes: Dictionary = phases.back().unit_changes
	if not changes.has(unit.unit_id):
		var values := {"health": unit.health, "cell": unit.cell.duplicate()}
		changes[unit.unit_id] = {
			"group": group.name, "created": false, "removed": false,
			"before": values, "after": values.duplicate(true),
		}
	return changes[unit.unit_id]


func record_inventory(group: Dictionary, before: Dictionary) -> void:
	var after: Dictionary = group.get("resources", {})
	if before == after:
		return
	var changes: Dictionary = phases.back().group_changes
	if not changes.has(group.name):
		changes[group.name] = {"before": before}
	changes[group.name]["after"] = after.duplicate(true)


func record_spawn(entry: Dictionary, child: Dictionary, cost: int) -> void:
	var action_id := record_action(entry, entry.unit.cell, [child.cell])
	var phase: Dictionary = phases.back()
	phase.actions[action_id]["spawned_unit_id"] = child.unit_id
	phase.unit_changes[child.unit_id] = {
		"group": entry.group.name, "created": true, "removed": false,
		"before": {}, "after": child.duplicate(true),
	}
	if cost > 0:
		record_hit(action_id, entry.unit, "self_damage", cost)


func record_move(entry: Dictionary, origin: Array, path: Array) -> void:
	var destination: Array = entry.unit.cell
	var action_id := record_action(entry, origin, [destination])
	var phase: Dictionary = phases.back()
	var action: Dictionary = phase.actions[action_id]
	action["destination"] = destination
	action["path"] = path.duplicate(true)
	var change := unit_change(entry.unit, entry.group)
	change.before.cell = origin
	change.after.cell = destination


## Called by the match owner when play continues. Hypothetical turns and
## ReplayV1 keep the input's planning metadata unchanged.
func advance_turn() -> void:
	final_state["turn"] = resolved_turn + 1
	phases.back()["next_turn"] = resolved_turn + 1


## Zero checkpoints returns the opening. The last includes match adjudication.
func reconstruct(phase_count: int) -> Dictionary:
	return rebuild_state(starting_state, phases, phase_count)


## A player view can supply its own filtered opening and checkpoints.
## Apply absolute values only. Never re-resolve orders or read the final snapshot.
static func rebuild_state(opening: Dictionary, checkpoints: Array, phase_count: int) -> Dictionary:
	if phase_count < 0 or phase_count > checkpoints.size():
		return {}
	var state := opening.duplicate(true)
	var groups := {}
	var units := {}
	for group in state.groups:
		groups[group.name] = group
		for unit in group.units:
			units[unit.unit_id] = unit
	for index in phase_count:
		var phase: Dictionary = checkpoints[index]
		# The resolver assigns increasing spawn IDs. JSON sorts keys as strings.
		var changed_ids: Array = phase.unit_changes.keys()
		changed_ids.sort()
		for uid in changed_ids:
			var change: Dictionary = phase.unit_changes[uid]
			if not groups.has(change.group) or change.created == units.has(uid) or (change.created and change.removed):
				return {}
			var roster: Array = groups[change.group].units
			if change.removed:
				roster.erase(units[uid])
				units.erase(uid)
			elif change.created:
				units[uid] = change.after.duplicate(true)
				roster.append(units[uid])
				if phase.has("transitions"):
					roster.sort_custom(func(a, b): return a.unit_id < b.unit_id)
			else:
				units[uid].merge(change.after.duplicate(true), true)
		for side in phase.group_changes:
			if not groups.has(side):
				return {}
			groups[side].resources = phase.group_changes[side].after.duplicate(true)
		for key in phase.tile_changes:
			var value = phase.tile_changes[key].after
			if phase.tile_changes[key].get("concealed", false):
				state.tile_resources.erase(key)
			else:
				state.tile_resources[key] = value.duplicate(true) if value is Dictionary else value
		if phase.has("next_unit_ids"):
			state["next_unit_ids"] = phase.next_unit_ids.duplicate()
		if phase.has("next_turn"):
			state["turn"] = phase.next_turn
		if phase.has("turn_outcome"):
			state.erase("turn_outcome")
			if not phase.turn_outcome.is_empty():
				state.turn_outcome = phase.turn_outcome.duplicate(true)
	return state


func _data() -> Dictionary:
	return {
		"version": VERSION, "match_id": match_id, "instance_id": instance_id,
		"resolved_turn": resolved_turn, "starting_state": starting_state, "orders": orders,
		"phases": phases, "final_state": final_state, "capture": capture, "outcome": outcome,
	}


func is_valid() -> bool:
	var data := _data()
	return _safe(data, false) and _valid(data, false)


func to_dict() -> Dictionary:
	return encode_record(_data())


static func encode_record(data: Dictionary) -> Dictionary:
	return _convert(data, true) if _safe(data, false) else {}


static func decode_record(data: Dictionary, player_view: bool) -> Dictionary:
	if not _safe(data, true):
		return {}
	var decoded: Dictionary = _convert(data, false)
	return decoded if _valid(decoded, player_view) else {}


static func from_dict(data: Dictionary) -> TurnResult:
	var decoded := decode_record(data, false)
	if decoded.is_empty():
		return null
	var result := TurnResult.new()
	result.match_id = decoded.match_id
	result.instance_id = decoded.instance_id
	result.resolved_turn = decoded.resolved_turn
	result.starting_state = decoded.starting_state
	result.orders = decoded.orders
	result.phases.assign(decoded.phases)
	result.final_state = decoded.final_state
	result.capture = decoded.capture
	result.outcome = decoded.outcome
	return result


## Godot parses JSON numbers as doubles and stringifies dictionary keys.
## Tag integer keys and large integers, escaping literal @ prefixes.
static func _convert(value: Variant, encode: bool, key := false) -> Variant:
	if value is Dictionary:
		var object := {}
		for k in value:
			object[_convert(k, encode, true)] = _convert(value[k], encode)
		return object
	if value is Array:
		var items := []
		for item in value:
			items.append(_convert(item, encode))
		return items
	if encode:
		if value is StringName:
			value = str(value)
		if value is int and (key or value > MAX_JSON_INT or value < -MAX_JSON_INT):
			return "@" + str(value)
		if value is String and value.begins_with("@"):
			return "@" + value
	else:
		if value is String and value.begins_with("@"):
			return value.substr(1) if value.begins_with("@@") else int(value.substr(1))
		if value is float and value == floor(value) and absf(value) <= MAX_JSON_INT:
			return int(value)
	return value


static func _safe(value: Variant, wire: bool, depth := 0) -> bool:
	if depth > 64:
		return false
	if value is Dictionary:
		for key in value:
			if not (key is String or key is StringName or (not wire and key is int)):
				return false
			if not _safe(key, wire, depth + 1) or not _safe(value[key], wire, depth + 1):
				return false
		return true
	if value is Array:
		for item in value:
			if not _safe(item, wire, depth + 1):
				return false
		return true
	if value is String and wire and value.begins_with("@") and not value.begins_with("@@"):
		return "@" + str(int(value.substr(1))) == value
	if value is float:
		return is_finite(value)
	return typeof(value) in [TYPE_NIL, TYPE_BOOL, TYPE_STRING, TYPE_STRING_NAME, TYPE_INT]


static func _cell(value: Variant) -> bool:
	return value is Array and value.size() == 2 and value[0] is int and value[1] is int


static func _position(unit: Variant) -> bool:
	return unit is Dictionary and unit.get("health") is int and _cell(unit.get("cell"))


static func _valid(data: Dictionary, player_view: bool) -> bool:
	if not (data.get("version") is int) or data.version != VERSION:
		return false
	for key in ["match_id", "instance_id"]:
		if not (data.get(key) is String) or data[key].is_empty():
			return false
	if not (data.get("resolved_turn") is int) or data.resolved_turn < 0:
		return false
	if player_view:
		if data.has("orders") or not (data.get("observer_group") is String) or data.observer_group.is_empty():
			return false
	elif not (data.get("orders") is Dictionary):
		return false
	for key in ["starting_state", "final_state", "capture", "outcome"]:
		if not (data.get(key) is Dictionary):
			return false
	if not (data.starting_state.get("groups") is Array and data.final_state.get("groups") is Array):
		return false
	for state in [data.starting_state, data.final_state]:
		for group in state.groups:
			if not (group is Dictionary and group.get("name") is String and group.get("units") is Array):
				return false
			for unit in group.units:
				if not _position(unit) or not unit.get("unit_id") is int:
					return false
	var names := Actions.ACTION_ORDER.duplicate()
	names.append("end of turn")
	if not (data.get("phases") is Array) or data.phases.size() != names.size():
		return false
	for i in names.size():
		var phase = data.phases[i]
		if not (phase is Dictionary) or phase.get("name") != names[i] or not _valid_phase(phase, player_view):
			return false
	return true


static func _valid_phase(phase: Dictionary, player_view: bool) -> bool:
	if player_view:
		if not phase.get("transitions") is Array:
			return false
		for event in phase.transitions:
			if not (event is Dictionary and event.get("unit_id") is int and event.get("group") is String
					and event.get("step") is int and event.step >= 0
					and _position(event.get("unit")) and event.unit.get("unit_id") == event.unit_id and event.get("event") in ["appear", "disappear"]):
				return false
	if phase.has("next_unit_ids") and (player_view or phase.name != "spawn" or not phase.next_unit_ids is Dictionary):
		return false
	if phase.has("next_turn") and (phase.name != "end of turn" or not phase.next_turn is int):
		return false
	if phase.has("turn_outcome") and (phase.name != "end of turn" or not phase.turn_outcome is Dictionary):
		return false
	if not (phase.get("actions") is Array and phase.get("hits") is Array and phase.get("unit_changes") is Dictionary):
		return false
	if not (phase.get("cancellations") is Array and phase.get("totals") is Dictionary):
		return false
	if not (phase.get("group_changes") is Dictionary):
		return false
	if not (phase.get("tile_changes") is Dictionary):
		return false
	for key in phase.tile_changes:
		var tile = phase.tile_changes[key]
		if not (key is String and tile is Dictionary and tile.has("before") and tile.has("after")):
			return false
	for group in phase.group_changes:
		var inventory = phase.group_changes[group]
		if not (group is String and inventory is Dictionary and inventory.get("before") is Dictionary and inventory.get("after") is Dictionary):
			return false
	for order in phase.cancellations:
		if not (order is Dictionary and order.get("actor_id") is int and (player_view or order.get("submission_id") is int)
				and order.get("action_key") is String and order.get("reason") is String and order.get("cause_phase") is String):
			return false
	for uid in phase.totals:
		var totals = phase.totals[uid]
		if not (uid is int and phase.unit_changes.has(uid) and totals is Dictionary and totals.get("damage") is int and totals.get("healing") is int):
			return false
	for i in phase.actions.size():
		var action = phase.actions[i]
		if not (action is Dictionary and action.get("action_id") is int and action.action_id == i
				and action.get("actor_id") is int and action.get("action_key") is String
				and _cell(action.get("origin")) and action.get("cells") is Array and action.cells.all(_cell) and action.get("passive") is bool):
			return false
		if not player_view and not action.passive and not (action.get("submission_id") is int):
			return false
		if phase.name.ends_with("move") != action.has("path"):
			return false
		if player_view and action.has("path") and not (action.get("start_step") is int and action.start_step > 0):
			return false
		if action.has("path") and not (action.path is Array and not action.path.is_empty()
				and action.path.all(_cell) and _cell(action.get("destination"))):
			return false
	if not (phase.get("effects") is Array):
		return false
	for event in phase.effects:
		if not (event is Dictionary and event.get("target_id") is int and event.get("kind") is String
				and event.get("event") in ["apply", "activate", "tick", "expire"] and event.get("duration") is int):
			return false
		if event.event == "apply" and (not player_view or event.has("action_id")) and not (event.get("action_id") is int and event.action_id >= 0 and event.action_id < phase.actions.size()):
			return false
	for hit in phase.hits:
		if not (hit is Dictionary and hit.get("target_id") is int and phase.totals.has(hit.target_id) and _cell(hit.get("cell"))
				and hit.get("amount") is int and hit.get("kind") is String):
			return false
		if hit.has("effect_id"):
			if not (hit.effect_id is int and hit.effect_id >= 0 and hit.effect_id < phase.effects.size()
					and phase.effects[hit.effect_id].target_id == hit.target_id):
				return false
		elif player_view and not hit.has("action_id") and not hit.has("source_id"):
			continue
		elif not (hit.get("action_id") is int and hit.action_id >= 0
				and hit.action_id < phase.actions.size() and hit.get("source_id") is int):
			return false
	for uid in phase.unit_changes:
		var change = phase.unit_changes[uid]
		if not (uid is int and change is Dictionary and change.get("before") is Dictionary and change.get("after") is Dictionary
				and change.get("group") is String and change.get("created") is bool and change.get("removed") is bool
				and (change.created or _position(change.before))):
			return false
		if player_view and not (change.get("disappeared") is bool and change.get("appeared") is bool):
			return false
		if player_view and change.disappeared:
			if not change.removed or not change.after.is_empty():
				return false
		elif not _position(change.after):
			return false
		if change.created and change.after.get("unit_id") != uid:
			return false
		if change.removed and change.before.get("unit_id") != uid:
			return false
	return true
