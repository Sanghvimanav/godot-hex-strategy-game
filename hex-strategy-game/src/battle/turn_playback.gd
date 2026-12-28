class_name TurnPlayback
extends RefCounted
## Presentation only. Input is an observer's prepared view, never submitted
## orders, the match or unfiltered combat records.

signal phase_started(index: int, phase: Dictionary)
signal phase_finished(index: int, phase: Dictionary)


const Summary := preload("res://src/battle/turn_summary.gd")

var _view: Dictionary
var _feedback: Node2D


func _init() -> void:
	phase_started.connect(_highlight_phase)
	phase_finished.connect(_show_outcome)


func _highlight_phase(index: int, _phase: Dictionary) -> void:
	Summary.show(_view, index, true)


func _show_outcome(index: int, _phase: Dictionary) -> void:
	Summary.show(_view, index)


func play(board: UnitsContainer, view: Dictionary) -> void:
	_view = view
	EventBus.show_replay_summary.emit([], "Turn %d actions" % view.resolved_turn)
	board.apply_display_state(view.starting_state)
	await board.get_tree().process_frame
	for index in view.phases.size():
		var phase: Dictionary = view.phases[index]
		if not Summary.observable(phase):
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
		var feedback := _show_feedback(board, phase)
		var units := board.get_all_units()
		await board._wait_for_death_animations(units)
		while units.any(func(unit): return is_instance_valid(unit) and unit.sprite.animation == &"hit" and unit.sprite.is_playing()):
			await board.get_tree().process_frame
		if feedback and feedback.is_running():
			await feedback.finished
		clear_feedback()
		board.apply_display_state(TurnResult.rebuild_state(view.starting_state, view.phases, index + 1))
		phase_finished.emit(index, phase)
	if not view.phases.any(Summary.observable):
		Summary.show(view, -1)
	board.apply_display_state(view.final_state)
	_view = {}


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


func _show_feedback(board: UnitsContainer, phase: Dictionary) -> Tween:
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
			_number("+%d" % total.healing, center + Vector2.RIGHT * (10 if total.damage else 0), Color("83f6aa"))
	var tween := _feedback.create_tween()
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


func clear_feedback() -> void:
	if is_instance_valid(_feedback):
		_feedback.hide()
		_feedback.queue_free()
	_feedback = null
