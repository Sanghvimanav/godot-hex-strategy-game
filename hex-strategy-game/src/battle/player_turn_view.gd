extends RefCounted
class_name PlayerTurnView
## Only this projection crosses the boundary into presentation and player history.


static func snapshot(state: Dictionary, observer: String) -> Dictionary:
	if observer.is_empty() or not state.groups.any(func(group): return group.name == observer):
		return {}
	var sight := _sight(state, observer)
	var view := {"observer_group": observer, "groups": [], "tile_resources": {}}
	for key in ["turn", "hex_radius", "command_hexes", "objectives", "turn_outcome"]:
		if state.has(key):
			view[key] = state[key]
	for key in state.get("tile_resources", {}):
		if sight.has(key):
			view.tile_resources[key] = state.tile_resources[key]
	for group in state.groups:
		var own: bool = group.name == observer
		var side := {"name": group.name, "units": [], "resources": group.get("resources", {}) if own else {}}
		for unit in group.units:
			if unit.health > 0 and unit.get("is_active", true) and (own or _visible(sight, unit.cell)):
				side.units.append(_unit(unit))
		side.units.sort_custom(func(a, b): return a.unit_id < b.unit_id)
		view.groups.append(side)
	return view.duplicate(true)


static func _unit(unit: Dictionary) -> Dictionary:
	var seen := {}
	for key in ["unit_id", "cell", "def_path", "health", "max_health", "energy", "max_energy", "is_active"]:
		if unit.has(key):
			seen[key] = unit[key]
	if unit.has("effects"):
		seen.effects = []
		for raw in unit.effects:
			var effect := {"kind": raw.kind, "duration": raw.duration, "params": {}}
			if raw.has("pending_first_tick"):
				effect.pending_first_tick = raw.pending_first_tick
			for key in ["heal_per_turn", "move_bonus"]:
				if raw.get("params", {}).has(key):
					effect.params[key] = raw.params[key]
			seen.effects.append(effect)
	return seen


static func _sight(state: Dictionary, observer: String) -> Dictionary:
	var visible := {}
	for group in state.groups:
		if group.name != observer:
			continue
		for unit in group.units:
			if unit.health <= 0 or not unit.get("is_active", true):
				continue
			var path: String = unit.get("def_path", "")
			var definition := load(path) as UnitDefinition if not path.is_empty() else null
			if definition != null:
				HexGrid.add_sight(visible, unit.cell[0], unit.cell[1], definition.sight_range)
	return visible


static func _visible(sight: Dictionary, cell: Array) -> bool:
	return sight.has(HexGrid.get_cell_key(cell[0], cell[1]))


static func _index(state: Dictionary) -> Dictionary:
	var units := {}
	for group in state.groups:
		for unit in group.units:
			units[unit.unit_id] = unit
	return units


static func prepare(result: TurnResult, observer: String) -> Dictionary:
	var opening := snapshot(result.starting_state, observer)
	if opening.is_empty():
		return {}
	var view := {"version": 1, "observer_group": observer, "match_id": result.match_id,
		"instance_id": result.instance_id, "resolved_turn": result.resolved_turn,
		"starting_state": opening, "phases": [], "final_state": snapshot(result.final_state, observer),
		"outcome": result.outcome, "capture": {}}
	var own := {}
	for side in opening.groups:
		if side.name == observer:
			for unit in side.units:
				own[unit.unit_id] = true
	if result.capture.has("occupants"):
		view.capture = {"occupants": {observer: result.capture.occupants.get(observer, [])},
			"completed": {observer: result.capture.completed.get(observer, false)}}
	var world := result.starting_state
	var before := opening
	for source in result.phases:
		var phase := {"name": source.name, "actions": [], "hits": [], "effects": [], "totals": {},
			"transitions": [], "unit_changes": {}, "group_changes": {}, "tile_changes": {}, "cancellations": []}
		for order in source.cancellations:
			if own.has(order.actor_id):
				phase.cancellations.append({"actor_id": order.actor_id, "action_key": order.action_key,
					"reason": order.reason, "cause_phase": order.cause_phase})
		if source.group_changes.has(observer):
			phase.group_changes[observer] = source.group_changes[observer]
		if source.name.ends_with("move"):
			_motion(phase, source, world, before, observer)
		else:
			_events(phase, source, _index(before), _sight(before, observer))
		world = TurnResult.rebuild_state(world, [source], 1)
		var after := snapshot(world, observer)
		_changes(phase, source, before, after)
		for key in ["next_turn", "turn_outcome"]:
			if source.has(key):
				phase[key] = source[key]
		view.phases.append(phase)
		before = after
	return view.duplicate(true)


static func _events(phase: Dictionary, source: Dictionary, units: Dictionary, sight: Dictionary) -> void:
	var actions := {}
	for item in source.actions:
		if not units.has(item.actor_id):
			continue
		var action := {"actor_id": item.actor_id, "action_id": phase.actions.size(),
			"action_key": item.action_key, "origin": item.origin, "passive": item.passive, "cells": []}
		for cell in item.cells:
			if _visible(sight, cell):
				action.cells.append(cell)
		if action.cells.size() == item.cells.size():
			if item.has("reason"):
				action.reason = item.reason
			if item.has("spawned_unit_id"):
				action.spawned_unit_id = item.spawned_unit_id
		actions[item.action_id] = action.action_id
		phase.actions.append(action)
	var effects := {}
	for i in source.effects.size():
		var item: Dictionary = source.effects[i]
		if units.has(item.target_id):
			var event := {"event": item.event, "kind": item.kind, "duration": item.duration, "target_id": item.target_id}
			if actions.has(item.get("action_id")):
				event.action_id = actions[item.action_id]
			effects[i] = phase.effects.size()
			phase.effects.append(event)
	for item in source.hits:
		if not units.has(item.target_id):
			continue
		var hit := {"target_id": item.target_id, "cell": item.cell, "kind": item.kind, "amount": item.amount}
		if actions.has(item.get("action_id")):
			hit.action_id = actions[item.action_id]
			hit.source_id = item.source_id
		elif effects.has(item.get("effect_id")):
			hit.effect_id = effects[item.effect_id]
		phase.hits.append(hit)
		phase.totals[item.target_id] = source.totals[item.target_id]


## Advance observers and targets together, one recorded hex at a time. Each
## consecutive run of visible edges is a separate animation. Never bridge fog.
static func _motion(phase: Dictionary, source: Dictionary, world: Dictionary, before: Dictionary, observer: String) -> void:
	var steps := 0
	for move in source.actions:
		steps = maxi(steps, move.path.size() - 1)
	if steps == 0:
		return
	var frame := world.duplicate(true)
	var actors := _index(frame)
	var previous := _index(before)
	var segments := {}
	var visible_step := 0
	for step in range(1, steps + 1):
		for move in source.actions:
			if step < move.path.size():
				actors[move.actor_id].cell = move.path[step]
		var now := _index(snapshot(frame, observer))
		# Do not expose elapsed steps with no visible edge or transition.
		if previous == now:
			continue
		visible_step += 1
		for group in frame.groups:
			for unit in group.units:
				var uid: int = unit.unit_id
				if previous.has(uid) != now.has(uid):
					_transition(phase, group.name, previous.get(uid, now.get(uid)), now.has(uid), visible_step)
					segments.erase(uid)
		for move in source.actions:
			var uid: int = move.actor_id
			if step >= move.path.size() or not previous.has(uid) or not now.has(uid):
				continue
			if not segments.has(uid):
				segments[uid] = {"actor_id": uid, "action_id": phase.actions.size(),
					"action_key": move.action_key, "origin": previous[uid].cell,
					"path": [previous[uid].cell], "passive": false, "start_step": visible_step}
				phase.actions.append(segments[uid])
			var segment: Dictionary = segments[uid]
			segment.path.append(now[uid].cell)
			segment.destination = now[uid].cell
			segment.cells = [segment.destination]
		previous = now


static func _transition(phase: Dictionary, group: String, unit: Dictionary, entering: bool, step := 0) -> void:
	phase.transitions.append({"event": "appear" if entering else "disappear",
		"group": group, "unit_id": unit.unit_id, "unit": unit, "step": step})


## Diff only the permitted snapshots. A lost contact must leave the seek
## roster just like a casualty, but carries no death or hidden end state.
static func _changes(phase: Dictionary, source: Dictionary, before: Dictionary, after: Dictionary) -> void:
	var old := _index(before)
	var current := _index(after)
	var groups := {}
	for state in [before, after]:
		for group in state.groups:
			for unit in group.units:
				groups[unit.unit_id] = group.name
	for uid in groups:
		var change: Dictionary = source.unit_changes.get(uid, {})
		var prior: Dictionary = old.get(uid, {})
		var next: Dictionary = current.get(uid, {})
		if prior == next and not phase.totals.has(uid):
			continue
		var lost: bool = next.is_empty() and not change.get("removed", false)
		var appeared: bool = prior.is_empty() and not change.get("created", false)
		if not phase.name.ends_with("move") and (lost or appeared):
			_transition(phase, groups[uid], prior if lost else next, appeared)
		if change.get("removed", false):
			next = {"health": 0, "cell": prior.cell}
		phase.unit_changes[uid] = {"group": groups[uid], "created": prior.is_empty(),
			"removed": not current.has(uid), "disappeared": lost, "appeared": appeared,
			"before": prior, "after": next}
	var tiles: Dictionary = before.tile_resources.duplicate()
	tiles.merge(after.tile_resources)
	for key in tiles:
		var prior = before.tile_resources.get(key)
		var next = after.tile_resources.get(key)
		if prior != next:
			phase.tile_changes[key] = {"before": prior, "after": next, "concealed": next == null}


static func to_dict(view: Dictionary) -> Dictionary:
	return TurnResult.encode_record(view)


static func from_dict(data: Dictionary) -> Dictionary:
	return TurnResult.decode_record(data, true)
