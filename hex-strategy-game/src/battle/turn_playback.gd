class_name TurnPlayback
extends RefCounted
## Presentation only. Input is an observer's prepared view, never submitted
## orders, the match or unfiltered combat records.

signal phase_started(index: int, phase: Dictionary)
signal phase_finished(index: int, phase: Dictionary)


func play(board: UnitsContainer, view: Dictionary) -> void:
	board.apply_display_state(view.starting_state)
	await board.get_tree().process_frame
	for index in view.phases.size():
		var phase: Dictionary = view.phases[index]
		if not _observable(phase):
			continue
		phase_started.emit(index, phase)
		await _animate(board, phase)
		# All participants have acted. Present the combined HP changes together
		# before refreshing fog or removing any dead actors.
		for id in phase.unit_changes:
			var change: Dictionary = phase.unit_changes[id]
			if change.created or change.disappeared:
				continue
			var target := board._find_unit_by_stable_id(id)
			if target and target.health != change.after.health:
				target.health = change.after.health
		var units := board.get_all_units()
		await board._wait_for_death_animations(units)
		while units.any(func(unit): return is_instance_valid(unit) and unit.sprite.animation == &"hit" and unit.sprite.is_playing()):
			await board.get_tree().process_frame
		board.apply_display_state(TurnResult.rebuild_state(view.starting_state, view.phases, index + 1))
		phase_finished.emit(index, phase)
	board.apply_display_state(view.final_state)


func _observable(phase: Dictionary) -> bool:
	for key in ["actions", "hits", "effects", "transitions", "cancellations", "unit_changes", "group_changes", "tile_changes"]:
		if not phase[key].is_empty():
			return true
	return false


func _animate(board: UnitsContainer, phase: Dictionary) -> void:
	var tracks := {}
	for action in phase.actions:
		if not tracks.has(action.actor_id):
			tracks[action.actor_id] = []
		tracks[action.actor_id].append(action)
	var pending := tracks.duplicate()
	for id in tracks:
		_play_actor(board, id, tracks[id], phase.transitions, pending)
	while not pending.is_empty():
		await board.get_tree().process_frame


func _play_actor(board: UnitsContainer, id: int, actions: Array, transitions: Array, pending: Dictionary) -> void:
	var actor := board._find_unit_by_stable_id(id)
	if actor == null:
		for transition in transitions:
			if transition.unit_id == id and transition.event == "appear":
				actor = board.add_display_unit(transition.group, transition.unit)
				break
	if actor:
		for action in actions:
			actor.global_position = Navigation.cell_to_world(_cell(action.origin), true)
			if action.has("path"):
				var path := []
				for point in action.path.slice(1):
					path.append(_cell(point))
				await actor.move_along_path(path)
			elif action.action_key not in ["reload", "recharge", "rest_no_energy"]:
				var definition := ActionDefinition.new()
				definition.action_key = action.action_key
				var cue := ActionInstance.new(definition, actor)
				for point in action.cells:
					cue.path.append(_cell(point))
				cue.end_point = cue.path.back() if not cue.path.is_empty() else _cell(action.origin)
				await actor.play_ability_animation(cue)
	pending.erase(id)


func _cell(point: Array) -> Vector2:
	return Vector2(point[0], point[1])
