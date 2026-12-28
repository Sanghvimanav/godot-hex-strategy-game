class_name TurnPlayback
extends RefCounted
## Presentation only. Input is an observer's prepared view, never submitted
## orders, the match or unfiltered combat records.

signal finished
signal phase_started(index: int, phase: Dictionary)
signal phase_finished(index: int, phase: Dictionary)


const Summary := preload("res://src/battle/turn_summary.gd")

const HEAL := preload("res://src/unit/art/effects/heal_effect.tscn")
const FLAME := preload("res://src/unit/art/effects/tile_flame.tscn")
const IMPACT := preload("res://src/unit/art/effects/target_damage_effect.tscn")

const SPEEDS := [1.0, 2.0, 4.0, 0.5]

var _board: UnitsContainer
var _speed_index := 0
var _paused := false
var _completed := 0
var _in_phase := false
var _seeking := false
var _rate := 1.0
var _skipped := false
var _aborted := false
var _view: Dictionary
var _feedback: Node2D
var _effects: Array[Node2D] = []
var _feedback_tween: Tween


func _init() -> void:
	phase_started.connect(_highlight_phase)
	phase_finished.connect(_show_outcome)


func _highlight_phase(index: int, _phase: Dictionary) -> void:
	Summary.show(_view, index, true)


func _show_outcome(index: int, _phase: Dictionary) -> void:
	Summary.show(_view, index)


func is_playing() -> bool:
	return not _view.is_empty()


func _cycle_speed() -> void:
	_speed_index = (_speed_index + 1) % SPEEDS.size()
	_update_rate()


func _toggle_pause() -> void:
	if _board.replaying:
		_paused = not _paused
		_update_rate()


func _update_rate() -> void:
	_rate = 0.0 if _paused else SPEEDS[_speed_index]
	for unit in _board.get_all_units():
		unit.set_animation_rate(_rate)
	if _feedback_tween and _feedback_tween.is_valid():
		_feedback_tween.set_speed_scale(_rate)
	for effect in _effects:
		if is_instance_valid(effect):
			effect.get_node("sprite").speed_scale = _rate
	EventBus.playback_controls_changed.emit(SPEEDS[_speed_index], _board.replaying, _paused)


func _navigation_changed() -> void:
	if _board.replaying:
		EventBus.replay_navigation_changed.emit(_in_phase or _completed > 0, _completed < _view.phases.size())


func _step(direction: int) -> void:
	# During animation the previous boundary is this phase's opening.
	var target := _completed if _in_phase and direction < 0 else _completed + direction
	if target >= 0 and target <= _view.phases.size():
		_seek(target, true)


func _restart() -> void:
	_seek(0, _paused)


func _seek(count: int, paused: bool) -> void:
	if _skipped:
		return
	_seeking = true
	_in_phase = false
	_completed = count
	_paused = paused
	clear_feedback()
	for unit in _board.get_all_units():
		unit.cancel_animation()
	_board.apply_display_state(TurnResult.rebuild_state(_view.starting_state, _view.phases, count))
	Summary.show(_view, count - 1, false, true)
	_update_rate()
	_navigation_changed()


func _wait_if_paused() -> void:
	while _paused and not _skipped and not _seeking:
		await _board.get_tree().process_frame
		if not is_instance_valid(_board) or not _board.is_inside_tree():
			abort()


func skip() -> void:
	_skipped = true


## Stop before applying a replacement snapshot. Await finished before
## replacing the board, or replay_finished when returning a parked draft.
func abort() -> void:
	_aborted = true
	skip()


func play(board: UnitsContainer, view: Dictionary) -> bool:
	if is_playing():
		return false
	_view = view
	_board = board
	_completed = 0
	_in_phase = false
	_seeking = false
	if board.replaying:
		EventBus.replay_step_requested.connect(_step)
		EventBus.replay_restart_requested.connect(_restart)
	EventBus.toggle_replay_pause_requested.connect(_toggle_pause)
	EventBus.cycle_playback_speed_requested.connect(_cycle_speed)
	_skipped = false
	_aborted = false
	EventBus.skip_playback_requested.connect(skip)
	EventBus.playback_changed.emit(true)
	EventBus.show_replay_summary.emit([], "Turn %d actions" % view.resolved_turn)
	board.apply_display_state(view.starting_state)
	_navigation_changed()
	_update_rate()
	await board.get_tree().process_frame
	if not is_instance_valid(board) or not board.is_inside_tree():
		abort()
	while not _skipped:
		_seeking = false
		await _wait_if_paused()
		if _seeking or _skipped:
			continue
		if _completed == view.phases.size():
			break
		var index := _completed
		var phase: Dictionary = view.phases[index]
		if not Summary.observable(phase):
			_completed += 1
			continue
		_in_phase = true
		_navigation_changed()
		phase_started.emit(index, phase)
		await _wait_if_paused()
		if _skipped or _seeking:
			continue
		var opening := TurnResult.rebuild_state(view.starting_state, view.phases, index)
		if not _matches_checkpoint(board, opening):
			push_warning("Playback display diverged. Restoring phase opening.")
			board.apply_display_state(opening)
		var completed := await _play_phase(board, phase)
		clear_feedback()
		if _skipped or _seeking:
			continue
		if not completed:
			push_warning("Playback animation interrupted. Restoring phase outcome.")
			for unit in board.get_all_units():
				unit.cancel_animation()
		board.apply_display_state(TurnResult.rebuild_state(view.starting_state, view.phases, index + 1))
		_completed += 1
		_in_phase = false
		_navigation_changed()
		phase_finished.emit(index, phase)
	if _skipped and is_instance_valid(board):
		for unit in board.get_all_units():
			unit.cancel_animation()
	var accepted := not _aborted
	if accepted:
		# Clear the checkpoint highlight even when only empty phases remained.
		Summary.show(view, view.phases.size() - 1)
		board.apply_display_state(view.final_state)
	if is_instance_valid(board):
		for unit in board.get_all_units():
			unit.set_animation_rate(1.0)
	if EventBus.replay_step_requested.is_connected(_step):
		EventBus.replay_step_requested.disconnect(_step)
		EventBus.replay_restart_requested.disconnect(_restart)
	_board = null
	_paused = false
	EventBus.toggle_replay_pause_requested.disconnect(_toggle_pause)
	EventBus.cycle_playback_speed_requested.disconnect(_cycle_speed)
	EventBus.skip_playback_requested.disconnect(skip)
	EventBus.playback_changed.emit(false)
	_view = {}
	finished.emit()
	return accepted


func _matches_checkpoint(board: UnitsContainer, state: Dictionary) -> bool:
	for group in state.groups:
		for spec in group.units:
			var unit := board._find_unit_by_stable_id(spec.unit_id)
			if not unit or unit.cell != _cell(spec.cell) or unit.health != spec.health or unit.energy != spec.get("energy", 0):
				return false
	return true


func _play_phase(board: UnitsContainer, phase: Dictionary) -> bool:
	if phase.name.ends_with("move") and not phase.transitions.is_empty():
		return await _play_motion(board, phase)
	if not await _play_actions(board, phase.actions):
		return false
	# Apply the combined HP change only after every participant has acted.
	for id in phase.unit_changes:
		var change: Dictionary = phase.unit_changes[id]
		if change.created or change.disappeared:
			continue
		var target := board._find_unit_by_stable_id(id)
		if not target:
			return false
		if target.health != change.after.health:
			target.health = change.after.health
	_feedback_tween = _show_feedback(board, phase)
	var units := board.get_all_units()
	var elapsed := 0.0
	while _feedback_pending(units):
		if _skipped or _seeking or elapsed > 3.0:
			return false
		await board.get_tree().process_frame
		if not is_instance_valid(board) or not board.is_inside_tree():
			abort()
			return false
		elapsed += board.get_process_delta_time() * _rate
		await _wait_if_paused()
	return true


## Synchronize visible edges only where the roster can change. An edge
## crossing fog is represented by its transition, never by a hidden path.
func _play_motion(board: UnitsContainer, phase: Dictionary) -> bool:
	var steps := {}
	for event in phase.transitions:
		steps.get_or_add(event.step, {"actions": [], "events": []}).events.append(event)
	for action in phase.actions:
		for i in range(1, action.path.size()):
			var step: int = action.start_step + i - 1
			var frame: Dictionary = steps.get_or_add(step, {"actions": [], "events": []})
			frame.actions.append({"actor_id": action.actor_id, "origin": action.path[i - 1],
				"path": [action.path[i - 1], action.path[i]]})
	var order := steps.keys()
	order.sort()
	for step in order:
		var frame: Dictionary = steps[step]
		if not await _play_actions(board, frame.actions):
			return false
		for event in frame.events:
			if not board.apply_sight_transition(event):
				return false
		board.refresh_display_fog()
		# Keep even a contact with no visible edges on screen for a beat.
		var remaining := 0.15 if frame.actions.is_empty() else 0.0
		while true:
			await board.get_tree().process_frame
			if not is_instance_valid(board) or not board.is_inside_tree():
				abort()
				return false
			await _wait_if_paused()
			if _skipped or _seeking:
				return false
			remaining -= board.get_process_delta_time() * _rate
			if remaining <= 0:
				break
	return true


func _play_actions(board: UnitsContainer, actions: Array) -> bool:
	var tracks := {}
	var actors := {}
	for action in actions:
		var id: int = action.actor_id
		if not tracks.has(id):
			tracks[id] = []
			actors[id] = board._find_unit_by_stable_id(id)
		tracks[id].append(action)

	_update_rate()
	# Advance each actor independently. No suspended actor coroutine survives
	# a removed node, a stopped sprite or a cancelled tween.
	var elapsed := 0.0
	while not tracks.is_empty():
		if _skipped or _seeking or elapsed > 10.0:
			return false
		for id in tracks.keys():
			if not is_instance_valid(actors[id]):
				return false
			var actor: Unit = actors[id]
			if not actor.is_inside_tree() or actor.animation_interrupted():
				return false
			if actor.animation_pending():
				continue
			if tracks[id].is_empty():
				tracks.erase(id)
			else:
				_start_action(actor, tracks[id].pop_front())
		if not tracks.is_empty():
			await board.get_tree().process_frame
			if not is_instance_valid(board) or not board.is_inside_tree():
				abort()
				return false
			elapsed += board.get_process_delta_time() * _rate
			await _wait_if_paused()

	return true


func _start_action(actor: Unit, action: Dictionary) -> void:
	actor.global_position = Navigation.cell_to_world(_cell(action.origin), true)
	if action.has("path"):
		var path := []
		for point in action.path.slice(1):
			path.append(_cell(point))
		actor.move_along_path(path)
	elif action.action_key not in ["reload", "recharge", "rest_no_energy"]:
		var definition := ActionDefinition.new()
		definition.action_key = action.action_key
		var cue := ActionInstance.new(definition, actor)
		for point in action.cells:
			cue.path.append(_cell(point))
		cue.end_point = cue.path.back() if not cue.path.is_empty() else _cell(action.origin)
		actor.begin_ability_animation(cue)


func _cell(point: Array) -> Vector2:
	return Vector2(point[0], point[1])


func _effect(scene: PackedScene, point: Vector2) -> void:
	var effect := scene.instantiate() as Node2D
	_board.add_child(effect)
	effect.global_position = point
	effect.get_node("sprite").speed_scale = _rate
	_effects.append(effect)


func _show_feedback(board: UnitsContainer, phase: Dictionary) -> Tween:
	for action in phase.actions:
		if action.action_key in ["attack_ray", "attack_hydralisk", "attack_spire"] and not action.cells.is_empty():
			_effect(IMPACT, Navigation.cell_to_world(_cell(action.cells.back()), true))
		elif action.action_key in ["attack_area_adjacent", "explode"]:
			for cell in action.cells:
				_effect(FLAME, Navigation.cell_to_world(_cell(cell), true))
	if phase.totals.is_empty():
		return null
	_feedback = Node2D.new()
	_feedback.z_index = 20
	board.add_child(_feedback)
	for id in phase.totals:
		var target := board._find_unit_by_stable_id(id)
		if not target:
			continue
		var total: Dictionary = phase.totals[id]
		var center := _feedback.to_local(target.global_position) + Vector2.UP * 34
		if total.damage:
			_number("-%d" % total.damage, center + Vector2.LEFT * (10 if total.healing else 0), Color("ff857b"))
		if total.healing:
			_effect(HEAL, target.global_position)
			_number("+%d" % total.healing, center + Vector2.RIGHT * (10 if total.damage else 0), Color("83f6aa"))
	var tween := _feedback.create_tween().set_speed_scale(_rate)
	tween.tween_property(_feedback, "position:y", -9.0, 0.55).set_trans(Tween.TRANS_SINE)
	return tween


func _number(text: String, center: Vector2, color: Color) -> void:
	var label := Label.new()
	label.text = text
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	label.add_theme_font_size_override("font_size", 12)
	label.add_theme_color_override("font_color", color)
	label.add_theme_constant_override("outline_size", 4)
	_feedback.add_child(label)
	label.position = center - label.get_minimum_size() / 2


func _feedback_pending(units: Array) -> bool:
	if _effects.any(is_instance_valid) or (_feedback_tween and _feedback_tween.is_running()):
		return true
	for unit in units:
		if is_instance_valid(unit) and (unit.is_death_animation_pending() or unit.sprite.animation == &"hit"):
			return true
	return false


func clear_feedback() -> void:
	for effect in _effects:
		if is_instance_valid(effect):
			effect.hide()
			effect.queue_free()
	_effects.clear()
	if _feedback_tween:
		_feedback_tween.kill()
		_feedback_tween = null
	if is_instance_valid(_feedback):
		_feedback.hide()
		_feedback.queue_free()
	_feedback = null
