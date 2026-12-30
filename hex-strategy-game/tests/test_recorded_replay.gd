extends RefCounted

const MARINE := "res://src/unit/definitions/marine.tres"


static func run_all(tests: Node) -> bool:
	var ok := await _navigate(tests)
	ok = await _spawn_step(tests) and ok
	ok = await _pause_move(tests) and ok
	ok = await _speed(tests) and ok
	ok = await _skip_feedback(tests) and ok
	ok = await _partial_draft(tests) and ok
	ok = await _terminal(tests) and ok
	return await _history(tests) and ok


static func _history(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [4, 0]}]},
	]})
	for turn in 9:
		for actor in board.get_all_units():
			_order(actor, "reload", actor.cell)
		# Exercise the red seat's observations without starting an external planner.
		board.ai_group_names.append("red")
		EventBus.execute_turn_requested.emit()
		board.ai_group_names.clear()
		await board.turn_presented
		await tests.get_tree().process_frame
	board.ai_group_names.append("red")
	var recent := LlmPlanningRecentTurns.build_for_llm(board)
	var analysis := board.match_full_turn_history
	var views := board.replay_turn_history
	var ok: bool = views.size() == 8 and views.front().turn == 2 and views.back().turn == 9 \
		and views.front().view.starting_state.groups[1].units.is_empty() \
		and analysis.size() == 9 and not analysis.front().recording.has("before_state") \
		and analysis.front().recording.actions.size() == 2 \
		and board.match_session.history().size() == 9 and recent.size() == 2 \
		and recent.back().actions.size() == 1 and recent.back().actions.front().unit_id == 2
	if ok:
		tests._pass("Eight blue replays, nine compact analysis turns and only red observations for planning")
	else:
		tests._fail("History retention or observer isolation failed: %s / %s / %s" % [views.size(), analysis.size(), recent])
	board.free()
	return ok


static func _terminal(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"offline_opponent": true, "groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0], "health": 1}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0], "health": 1}]},
	]})
	var pair := board.get_all_units()
	for i in 2:
		_order(pair[i], "attack_short", pair[1 - i].cell)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var phase := board.battle_phase
	EventBus.replay_turn_requested.emit(1)
	var started := board.get_all_units().size() == 2
	if started:
		for i in 4:
			EventBus.replay_step_requested.emit(1)
		started = board.get_all_units().is_empty()
		EventBus.replay_step_requested.emit(-1)
		started = started and board.get_all_units().size() == 2
		EventBus.toggle_replay_pause_requested.emit()
		await EventBus.replay_finished
	var ok := started and board.get_all_units().is_empty() and board.battle_phase == phase \
		and not board.can_execute_turn() and board.match_session.history().size() == 1
	if ok:
		tests._pass("Replay restores eliminated units temporarily and returns to game over")
	else:
		tests._fail("Terminal replay should show both actors and return to game over")
	board.free()
	return ok


static func _partial_draft(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0]}]},
	]})
	var pair := board.get_all_units()
	var checkpoints := []
	board.playback.phase_finished.connect(func(index, _phase):
		var row := [index]
		for actor in board.get_all_units():
			row.append([actor.get_meta("unit_id"), actor.cell, actor.health])
		checkpoints.append(row))
	for i in 2:
		_order(pair[i], "attack_short", pair[1 - i].cell)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var live := checkpoints.duplicate(true)
	checkpoints.clear()
	_order(pair[0], "reload", pair[0].cell)
	var draft := pair[0].planned_action
	var selector := preload("res://src/battle/action_selector.tscn").instantiate()
	board.add_child(selector)
	EventBus.unit_pick_requested.emit(pair[1])
	selector.move_buttons.get_child(0).pressed.emit()
	var selected := board.selected_action_key
	pair[1].hide()
	var history := board.match_session.history()
	EventBus.replay_turn_requested.emit(1)
	EventBus.replay_turn_requested.emit(1)
	await EventBus.replay_finished
	var ok: bool = not live.is_empty() and checkpoints == live and board.get_all_units() == pair \
		and selector.visible and selector.show_all_btn.visible and board.selected_action_key == selected \
		and board.current_unit == pair[1] and pair[0].planned_action == draft and not pair[1].visible \
		and board.turn_number == 2 and board.battle_phase == BattlePhase.Phase.PLANNING \
		and board.match_session.history() == history
	if ok:
		tests._pass("Replay repeats live checkpoints once and restores the partial draft")
	else:
		tests._fail("Replay disagreed with live checkpoints or disturbed the draft: %s / %s" % [checkpoints, live])
	board.free()
	return ok


static func _order(unit: Unit, key: String, target: Vector2) -> void:
	var definition := ActionDefinition.new()
	definition.action_key = key
	unit.planned_action = ActionInstance.new(definition, unit)
	unit.planned_action.end_point = target


static func _skip_feedback(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0], "health": 1}]},
	]})
	var pair := board.get_all_units()
	for i in 2:
		_order(pair[i], "attack_short", pair[1 - i].cell)
	var deaths := []
	pair[1].death_animation_complete.connect(func(): deaths.append(true))
	EventBus.execute_turn_requested.emit()
	await _skip_on_death(tests, pair[1])
	if board.playback.is_playing():
		await board.turn_presented
	await tests.get_tree().process_frame
	var survivor := pair[0]
	_order(survivor, "reload", survivor.cell)
	var draft := survivor.planned_action
	var history := board.match_session.history()
	var saved := board.replay_turn_history.duplicate(true)
	EventBus.replay_turn_requested.emit(1)
	var replay := board.get_all_units()
	var frozen := false
	if replay.size() == 2:
		replay[1].death_animation_complete.connect(func(): deaths.append(true))
		frozen = await _skip_on_death(tests, replay[1], true)
	if board.replaying:
		await EventBus.replay_finished
	await tests.get_tree().create_timer(2.1).timeout
	var ok := frozen and replay.size() == 2 and deaths.is_empty() and survivor.visible and survivor.health > 0 \
		and survivor.planned_action == draft and board.get_all_units() == [survivor] \
		and survivor.sprite.animation == &"idle" and survivor.sprite.modulate == Color.WHITE \
		and board.match_session.history() == history and saved == board.replay_turn_history
	board.free()
	if ok:
		tests._pass("Skipping during damage and death preserves the survivor and draft past the timeout")
	else:
		tests._fail("Damage or death outlived skip, or replay disturbed the draft")
	return ok


static func _skip_on_death(tests: Node, target: Unit, pause := false) -> bool:
	for frame in 500:
		if not is_instance_valid(target):
			return false
		if target.is_death_animation_pending():
			var frozen := true
			if pause:
				EventBus.toggle_replay_pause_requested.emit()
				var progress := target.sprite.frame_progress
				var index := target.sprite.frame
				await tests.get_tree().create_timer(3.2).timeout
				frozen = is_instance_valid(target) and target.visible and target.is_death_animation_pending() \
					and target.sprite.frame == index and target.sprite.frame_progress == progress
				EventBus.replay_restart_requested.emit()
				frozen = frozen and target.health == 1 and target.visible and not target.is_death_animation_pending()
			EventBus.skip_playback_requested.emit()
			return frozen
		await tests.get_tree().process_frame
	return false


static func _speed(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	var panel := preload("res://src/battle/replay_summary_panel.tscn").instantiate()
	tests.add_child(panel)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0]}]},
	]})
	var pair := board.get_all_units()
	var hits := []
	for i in 2:
		_order(pair[i], "attack_short", pair[1 - i].cell)
		pair[i].attack_complete.connect(func(): hits.append([pair[0].health, pair[1].health]))
	pair[0].sprite.speed_scale = 1.5
	EventBus.execute_turn_requested.emit()
	await pair[0].attack_beginning
	var speed := panel.find_child("speed", true, false) as Button
	var pause := panel.find_child("pause", true, false) as Button
	var ok := speed != null and speed.is_visible_in_tree() and pause != null and not pause.visible
	if ok:
		for rate in [2.0, 4.0, 0.5, 1.0, 2.0]:
			speed.pressed.emit()
			ok = ok and pair[0].sprite.speed_scale == rate * 1.5 and pair[1].sprite.speed_scale == rate
	await board.turn_presented
	await tests.get_tree().process_frame
	ok = ok and hits == [[4, 4], [4, 4]] and pair[0].health == 3 and pair[1].health == 3 \
		and pair[0].sprite.speed_scale == 1.5 and not speed.is_visible_in_tree()
	panel.free()
	board.free()
	if ok:
		tests._pass("Live speed changes preserve both attacks and restore sprite rates")
	else:
		tests._fail("Live speed controls or combined outcome failed")
	return ok


static func _pause_move(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	var panel := preload("res://src/battle/replay_summary_panel.tscn").instantiate()
	tests.add_child(panel)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [4, 0]}]},
	]})
	var pair := board.get_all_units()
	_order(pair[0], "move_short", Vector2.RIGHT)
	pair[0].planned_action.path = [Vector2.ZERO]
	_order(pair[1], "reload", pair[1].cell)
	var checkpoints := []
	board.playback.phase_finished.connect(func(index, _phase):
		checkpoints.append([index, board.get_all_units()[0].cell]))
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var live := checkpoints.duplicate()
	checkpoints.clear()
	_order(pair[0], "reload", pair[0].cell)
	var draft := pair[0].planned_action
	EventBus.replay_turn_requested.emit(1)
	var actor := board.get_all_units()[0]
	actor.move_speed_per_cell = 0.4
	var completions := []
	actor.movement_complete.connect(func(): completions.append(actor.cell))
	var pause := panel.find_child("pause", true, false) as Button
	var speed := panel.find_child("speed", true, false) as Button
	await tests.get_tree().create_timer(0.1).timeout
	var ok := pause.is_visible_in_tree()
	if ok:
		var position := actor.position
		pause.pressed.emit()
		speed.pressed.emit()
		speed.pressed.emit()
		await tests.get_tree().create_timer(0.5).timeout
		ok = board.replaying and actor.position == position and checkpoints.is_empty() \
			and completions.is_empty() and pause.text == "Resume" and speed.text == "4×"
		pause.pressed.emit()
	if board.replaying:
		await EventBus.replay_finished
	ok = ok and checkpoints == live and completions == [Vector2.RIGHT] and pair[0].planned_action == draft
	panel.free()
	board.free()
	if ok:
		tests._pass("Paused movement stays fixed through speed changes and resumes to the live checkpoints")
	else:
		tests._fail("Replay movement, pause, speed changes or draft restoration failed")
	return ok


static func _navigate(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	var panel := preload("res://src/battle/replay_summary_panel.tscn").instantiate()
	tests.add_child(panel)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [3, 0]}]},
	]})
	var pair := board.get_all_units()
	_order(pair[0], "move_short", Vector2.RIGHT)
	pair[0].planned_action.path = [Vector2.ZERO]
	_order(pair[1], "reload", pair[1].cell)
	var live := []
	board.playback.phase_finished.connect(func(index, _phase):
		if index == 2 and not board.replaying:
			live.append(_roster(board)))
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	_order(pair[0], "reload", pair[0].cell)
	var draft := pair[0].planned_action
	var history := board.match_session.history()
	var previous := panel.find_child("previous", true, false) as Button
	var next := panel.find_child("next", true, false) as Button
	var restart := panel.find_child("restart", true, false) as Button
	EventBus.replay_turn_requested.emit(1)
	var ok := previous != null and next != null and restart != null and previous.is_visible_in_tree()
	if ok:
		var actor := board.get_all_units()[0]
		actor.move_speed_per_cell = 0.5
		var movements := []
		actor.movement_complete.connect(func(): movements.append(actor.cell))
		await tests.get_tree().create_timer(0.1).timeout
		next.pressed.emit()
		ok = [_roster(board)] == live and board.get_all_units().size() == 2 and panel.header.text.ends_with("▶ Move")
		previous.pressed.emit()
		await tests.get_tree().create_timer(0.6).timeout
		ok = ok and movements.is_empty() and actor.cell == Vector2.ZERO and board.get_all_units().size() == 1 \
			and panel.header.text.ends_with("▶ Fast Ability") and panel.lines_container.get_child_count() == 0
		panel.find_child("speed", true, false).pressed.emit()
		next.pressed.emit()
		ok = ok and [_roster(board)] == live
		for i in 5:
			next.pressed.emit()
		ok = ok and next.disabled and panel.header.text.ends_with("▶ End Of Turn")
		restart.pressed.emit()
		ok = ok and previous.disabled and panel.lines_container.get_child_count() == 0 and actor.cell == Vector2.ZERO
		panel.find_child("pause", true, false).pressed.emit()
	if board.replaying:
		await EventBus.replay_finished
	ok = ok and pair[0].planned_action == draft and board.match_session.history() == history
	panel.free()
	board.free()
	if ok:
		tests._pass("Replay steps restore sight, empty checkpoints and summary, then restart into the draft")
	else:
		tests._fail("Replay navigation disagreed with live movement or changed the draft")
	return ok


static func _roster(board: UnitsContainer) -> Array:
	var rows := []
	for actor in board.get_all_units():
		rows.append([actor.get_meta("unit_id"), actor.cell, actor.health, actor.visible])
	return rows


static func _spawn_step(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "resources": {"people": 5}, "units": [
			{"def_path": "res://src/unit/definitions/fester.tres", "health": 6, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [5, 0]}]},
	]})
	var pair := board.get_all_units()
	_order(pair[0], "spawn_shardling", pair[0].cell)
	_order(pair[1], "reload", pair[1].cell)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var roster := board.get_all_units()
	EventBus.replay_turn_requested.emit(1)
	for i in 7:
		EventBus.replay_step_requested.emit(1)
	var spawned := _roster(board)
	EventBus.replay_step_requested.emit(-1)
	var ok: bool = spawned.size() == 2 and spawned[0][2] == 2 and board.get_all_units().size() == 1 		and board.get_all_units()[0].health == 6 and board.get_node("blue").get_meta("resource_inventory").people == 5
	EventBus.replay_step_requested.emit(1)
	ok = ok and _roster(board) == spawned and board.get_node("blue").get_meta("resource_inventory").people == 2
	EventBus.skip_playback_requested.emit()
	await EventBus.replay_finished
	ok = ok and board.get_all_units() == roster and board.match_session.history().size() == 1
	board.free()
	if ok:
		tests._pass("Stepping through spawn restores HP, inventory and the historical roster before skip")
	else:
		tests._fail("Spawn replay diverged or charged the cost twice: %s" % [spawned])
	return ok
