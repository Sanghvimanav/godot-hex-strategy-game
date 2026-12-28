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


func begin_phase(name: String) -> Dictionary:
	var phase := {"name": name, "actions": [], "cancellations": [], "hits": [], "totals": {}, "unit_changes": {}}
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
	var uid: int = target.unit_id
	phase.hits.append({
		"action_id": action_id, "source_id": phase.actions[action_id].actor_id,
		"target_id": uid, "kind": kind, "cell": target.cell.duplicate(), "amount": amount,
	})
	if not phase.totals.has(uid):
		phase.totals[uid] = {"damage": 0, "healing": 0}
	phase.totals[uid]["healing" if kind == "heal" else "damage"] += amount
	# Attacks precede support. A full-health target can still benefit by offsetting damage.
	if kind == "damage" or (kind == "heal" and (
			target.health < target.get("max_health", 2) or phase.totals[uid].damage > 0)):
		phase.actions[action_id].erase("reason")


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


func record_move(entry: Dictionary, origin: Array, path: Array) -> void:
	var destination: Array = entry.unit.cell
	var action_id := record_action(entry, origin, [destination])
	var phase: Dictionary = phases.back()
	var action: Dictionary = phase.actions[action_id]
	action["destination"] = destination
	action["path"] = path.duplicate(true)
	phase.unit_changes[entry.unit.unit_id] = {
		"before": {"cell": origin}, "after": {"cell": destination},
	}


func to_dict() -> Dictionary:
	var data := {
		"version": VERSION, "match_id": match_id, "instance_id": instance_id,
		"resolved_turn": resolved_turn, "starting_state": starting_state, "orders": orders,
		"phases": phases, "final_state": final_state, "capture": capture, "outcome": outcome,
	}
	return _convert(data, true) if _safe(data, false) else {}


static func from_dict(data: Dictionary) -> TurnResult:
	if not _safe(data, true):
		return null
	var decoded: Dictionary = _convert(data, false)
	if not _valid(decoded):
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


static func _valid(data: Dictionary) -> bool:
	if not (data.get("version") is int) or data.version != VERSION:
		return false
	for key in ["match_id", "instance_id"]:
		if not (data.get(key) is String) or data[key].is_empty():
			return false
	if not (data.get("resolved_turn") is int) or data.resolved_turn < 0:
		return false
	for key in ["starting_state", "orders", "final_state", "capture", "outcome"]:
		if not (data.get(key) is Dictionary):
			return false
	if not (data.starting_state.get("groups") is Array and data.final_state.get("groups") is Array):
		return false
	var names := Actions.ACTION_ORDER.duplicate()
	names.append("end of turn")
	if not (data.get("phases") is Array) or data.phases.size() != names.size():
		return false
	for i in names.size():
		var phase = data.phases[i]
		if not (phase is Dictionary) or phase.get("name") != names[i] or not _valid_phase(phase):
			return false
	return true


static func _valid_phase(phase: Dictionary) -> bool:
	if not (phase.get("actions") is Array and phase.get("hits") is Array and phase.get("unit_changes") is Dictionary):
		return false
	if not (phase.get("cancellations") is Array and phase.get("totals") is Dictionary):
		return false
	for order in phase.cancellations:
		if not (order is Dictionary and order.get("actor_id") is int and order.get("submission_id") is int
				and order.get("action_key") is String and order.get("reason") is String and order.get("cause_phase") is String):
			return false
	for uid in phase.totals:
		var totals = phase.totals[uid]
		if not (uid is int and totals is Dictionary and totals.get("damage") is int and totals.get("healing") is int):
			return false
	for i in phase.actions.size():
		var action = phase.actions[i]
		if not (action is Dictionary and action.get("action_id") is int and action.action_id == i
				and action.get("actor_id") is int and action.get("action_key") is String
				and action.get("origin") is Array and action.get("cells") is Array and action.get("passive") is bool):
			return false
		if not action.passive and not (action.get("submission_id") is int):
			return false
		if phase.name.ends_with("move") and not (action.get("path") is Array and action.get("destination") is Array):
			return false
	for hit in phase.hits:
		if not (hit is Dictionary and hit.get("action_id") is int and hit.action_id >= 0
				and hit.action_id < phase.actions.size() and hit.get("source_id") is int
				and hit.get("target_id") is int and phase.totals.has(hit.target_id) and hit.get("cell") is Array
				and hit.get("amount") is int and hit.get("kind") is String):
			return false
	for uid in phase.unit_changes:
		var change = phase.unit_changes[uid]
		if not (uid is int and change is Dictionary and change.get("before") is Dictionary and change.get("after") is Dictionary):
			return false
	return true
