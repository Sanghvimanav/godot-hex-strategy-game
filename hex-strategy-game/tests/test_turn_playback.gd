extends RefCounted

const MARINE := "res://src/unit/definitions/marine.tres"


static func run_all(tests: Node) -> bool:
	var ok := await _recover_roster(tests)
	ok = await _mid_move_sight(tests) and ok
	ok = await _resync(tests) and ok
	ok = await _visible_effects(tests) and ok
	ok = await _recover(tests) and ok
	ok = await _skip_movement(tests) and ok
	ok = await _mutual_kill(tests, 0) and ok
	ok = await _mutual_kill(tests, 1) and ok
	ok = await _contact(tests) and ok
	ok = await _overkill(tests) and ok
	ok = await _cancelled_order(tests) and ok
	ok = await _lost_contact(tests) and ok
	return await _unseen_hit_and_heal(tests) and ok


static func _order(unit: Unit, key: String, target: Vector2, path := []) -> void:
	var definition := ActionDefinition.new()
	definition.action_key = key
	var action := ActionInstance.new(definition, unit)
	action.end_point = target
	action.path = path
	unit.planned_action = action


static func _mutual_kill(tests: Node, faster: int) -> bool:
	var board := UnitsContainer.new()
	board.multiplayer_my_group = "blue"
	tests.add_child(board)
	board.apply_scenario({"offline_opponent": true, "groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0], "health": 1}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0], "health": 1}]},
	]})
	var pair := board.get_all_units()
	var events := []
	for i in 2:
		var actor := pair[i]
		_order(actor, "attack_short", pair[1 - i].cell)
		actor.sprite.speed_scale = 5 if i == faster else 2
		actor.attack_complete.connect(func():
			events.append([i, pair[0].health, pair[1].health, pair[1 - i].sprite.animation]))
		actor.death_animation_complete.connect(func(): events.append("death"))
	board.turn_committed.connect(func(_result):
		pair[0].global_position = Navigation.cell_to_world(Vector2(4, 0)))
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var ok := events == [[faster, 1, 1, &"attack"], [1 - faster, 1, 1, &"idle"], "death", "death"] \
		and board.match_session.closed and board.get_active_units().is_empty() \
		and board.battle_phase != BattlePhase.Phase.PLANNING
	board.free()
	if not ok:
		tests._fail("Both attacks finish before either death, even on a displaced board: %s" % [events])
	else:
		tests._pass("Recorded mutual kill with actor %d finishing first" % faster)
	return ok


static func _contact(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [
			{"def_path": "res://src/unit/definitions/scout.tres", "cell": [0, 0], "health": 1},
			{"def_path": "res://src/unit/definitions/scout.tres", "cell": [1, 0], "health": 3, "max_health": 3}]},
		{"name": "red", "units": [{"def_path": "res://src/unit/definitions/zergling.tres", "cell": [0, 0]}]},
	]})
	var actors := board.get_all_units()
	_order(actors[0], "reload", Vector2.ZERO)
	_order(actors[1], "move_short", Vector2(2, 0), [Vector2(1, 0)])
	_order(actors[2], "fast_move", Vector2(1, 0), [Vector2.ZERO])
	var checkpoints := []
	var summaries := []
	var collect := func(lines, _title): summaries.append("\n".join(lines))
	EventBus.show_replay_summary.connect(collect)
	board.playback.phase_finished.connect(func(_i, phase):
		checkpoints.append([phase.name, actors[1].cell, actors[1].health, actors[0].health])
		if phase.name == "fast move":
			actors[2].global_position = actors[0].global_position)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	EventBus.show_replay_summary.disconnect(collect)
	var ok: bool = checkpoints.has(["fast ability", Vector2(1, 0), 2, 1]) \
		and checkpoints.has(["move", Vector2(2, 0), 2, 1]) \
		and summaries.size() > 1 and "▶ Fast Move" in summaries[1] \
		and "Ability" not in summaries[1] and "triggered Passive Attack" in summaries.back() \
		and "▶" not in summaries.back() and board.turn_number == 2 and board.battle_phase == BattlePhase.Phase.PLANNING
	board.free()
	if not ok:
		tests._fail("Passive contact must precede ordinary movement: %s" % [summaries])
	else:
		tests._pass("Recorded Fast Move contact survives a displaced attacker")
	return ok


static func _unseen_hit_and_heal(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [
			{"def_path": "res://src/unit/definitions/mountain.tres", "cell": [0, 0], "health": 1},
			{"def_path": "res://src/unit/definitions/medic.tres", "cell": [-1, 0], "energy": 4}]},
		{"name": "red", "units": [{"def_path": "res://src/unit/definitions/scout.tres", "cell": [2, 0]}]},
	]})
	var actors := board.get_all_units()
	_order(actors[0], "rest_no_energy", Vector2.ZERO)
	_order(actors[1], "heal_adjacent", Vector2.ZERO)
	_order(actors[2], "attack_ray", Vector2.ZERO)
	var cues := []
	var indicators := []
	var observe := func():
		if board.find_child("target_damage_effect*", true, false) != null:
			cues.append("source-specific impact")
		for label in board.find_children("*", "Label", true, false):
			if label.is_visible_in_tree() and label.text in ["-1", "+1"] and not indicators.has(label.text):
				indicators.append(label.text)
	tests.get_tree().process_frame.connect(observe)
	var summaries := []
	var collect := func(lines, _title): summaries.append("\n".join(lines))
	EventBus.show_replay_summary.connect(collect)
	actors[2].attack_beginning.connect(func(_ac): cues.append("shot"))
	actors[0].death_animation_complete.connect(func(): cues.append("death"))
	board.playback.phase_finished.connect(func(_i, phase):
		if phase.name == "ability":
			cues.append([phase.totals.get(1), actors[0].health, actors[1].energy]))
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	EventBus.show_replay_summary.disconnect(collect)
	tests.get_tree().process_frame.disconnect(observe)
	var ok: bool = indicators.has("-1") and indicators.has("+1") and actors[0].health_bar.value == 1 \
		and "Mountain #1 took 1 damage from an unseen source" in summaries.back() \
		and "1 HP → 1 (1 damage, 1 healing)" in summaries.back() \
		and "Scout" not in str(summaries) and "Attack Ray" not in str(summaries) \
		and cues == [[{"damage": 1, "healing": 1}, 1, 3]] \
		and not board.get_node("red").get_child(0).visible
	board.free()
	if not ok:
		tests._fail("Hidden shot and healing offset without a death or source cue: %s %s" % [summaries, indicators])
	else:
		tests._pass("Hidden shot and healing offset without a death or source cue")
	return ok


static func _overkill(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	const BANELING := "res://src/unit/definitions/baneling.tres"
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": "res://src/unit/definitions/scout.tres", "cell": [0, 0], "health": 2}]},
		{"name": "red", "units": [
			{"def_path": BANELING, "cell": [-1, 0]}, {"def_path": BANELING, "cell": [1, 0]}]},
	]})
	var actors := board.get_all_units()
	_order(actors[0], "attack_ray", Vector2(0, 1))
	_order(actors[1], "explode", actors[1].cell)
	_order(actors[2], "explode", actors[2].cell)
	var flames := []
	var count_flames := func(node: Node):
		if node is AnimatedSprite2D and node.sprite_frames == preload("res://src/unit/art/mage/tile_flame_spriteframes.tres"):
			flames.append(node)
	tests.get_tree().node_added.connect(count_flames)
	var summaries := []
	var collect := func(lines, _title): summaries.append("\n".join(lines))
	EventBus.show_replay_summary.connect(collect)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	EventBus.show_replay_summary.disconnect(collect)
	var summary: String = summaries.back()
	await tests.get_tree().process_frame
	tests.get_tree().node_added.disconnect(count_flames)
	# Each explosion covers its center and six neighbors, once per action.
	var ok := flames.size() == 14 and summary.count("Scout #1 took 2 damage from Baneling") == 2 \
		and "2 HP → 0 (4 damage)" in summary and summary.count("eliminated") == 3 \
		and "miss" in summary and "triggered" not in summary and "killed" not in summary
	board.free()
	if not ok:
		tests._fail("Expected 14 flames, both hits, a miss and separate eliminations. Saw %d flames, %s" % [flames.size(), summary])
	else:
		tests._pass("Overkill shows both contributions without assigning a killing blow")
	return ok


static func _cancelled_order(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [
			{"def_path": "res://src/unit/definitions/scout.tres", "cell": [0, 0], "health": 1},
			{"def_path": "res://src/unit/definitions/medic.tres", "cell": [1, 0], "energy": 4},
			{"def_path": MARINE, "cell": [2, 0]}]},
		{"name": "red", "units": [{"def_path": "res://src/unit/definitions/zergling.tres", "cell": [0, 0]}]},
	]})
	var actors := board.get_all_units()
	_order(actors[0], "move_short", Vector2(1, 0), [Vector2.ZERO])
	_order(actors[1], "heal_adjacent", Vector2(2, 0))
	_order(actors[2], "rest_no_energy", actors[2].cell)
	_order(actors[3], "rest_no_energy", actors[3].cell)
	var summaries := []
	var collect := func(lines, _title): summaries.append("\n".join(lines))
	EventBus.show_replay_summary.connect(collect)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	EventBus.show_replay_summary.disconnect(collect)
	await tests.get_tree().process_frame
	board.free()
	var summary: String = summaries.back()
	if "cancelled" not in summary or "eliminated in Fast Ability" not in summary \
			or "ineffective heal" not in summary:
		tests._fail("Distinguish a cancelled order from ineffective healing: %s" % summary)
		return false
	tests._pass("A cancelled order is distinct from ineffective healing")
	return true


static func _lost_contact(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [
			{"def_path": "res://src/unit/definitions/baneling.tres", "cell": [2, 0]}]},
	]})
	var result := board.match_session.submit({"red": [
		{"unit_id": 2, "action_key": "move_short", "path": [[2, 0]], "end_point": [3, 0]},
		{"unit_id": 2, "action_key": "explode", "path": [], "end_point": [3, 0]}]})
	var summaries := []
	var collect := func(lines, _title): summaries.append("\n".join(lines))
	EventBus.show_replay_summary.connect(collect)
	await board.playback.play(board, PlayerTurnView.prepare(result, "blue"))
	EventBus.show_replay_summary.disconnect(collect)
	board.free()
	if not result.final_state.groups[1].units.is_empty() or "left sight" not in summaries.back() \
			or "eliminated" in str(summaries) or "Explode" in str(summaries) or "Slow Ability" in str(summaries):
		tests._fail("Losing sight must conceal a later explosion and death: %s" % [summaries])
		return false
	tests._pass("Losing sight conceals a later explosion and death")
	return true


static func _skip_movement(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	var panel := preload("res://src/battle/replay_summary_panel.tscn").instantiate()
	tests.add_child(panel)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [4, 0]}]},
	]})
	var actors := board.get_all_units()
	var actor := actors[0]
	actor.move_speed_per_cell = 0.4
	var completed := []
	actor.movement_complete.connect(func(): completed.append(true))
	_order(actor, "move_short", Vector2(1, 0), [Vector2.ZERO])
	_order(actors[1], "reload", actors[1].cell)
	EventBus.execute_turn_requested.emit()
	await tests.get_tree().create_timer(0.1).timeout
	var skip := panel.find_child("skip", true, false) as Button
	var available := skip != null and skip.is_visible_in_tree()
	if available:
		skip.pressed.emit()
	if board.turn_number == 1:
		await board.turn_presented
	await tests.get_tree().create_timer(0.5).timeout
	var ok: bool = available and completed.is_empty() and not skip.is_visible_in_tree() and actor.cell == Vector2(1, 0) \
		and board.turn_number == 2 and board.match_session.history().size() == 1 \
		and panel.lines_container.get_child_count() > 0 and "▶" not in panel.header.text
	board.free()
	panel.free()
	if ok:
		tests._pass("Skip stops movement and completes the summary and turn once")
	else:
		tests._fail("Skip missing or movement survived exit")
	return ok


static func _recover(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0]}]},
	]})
	var pair := board.get_all_units()
	for i in 2:
		_order(pair[i], "attack_short", pair[1 - i].cell)
	var completions := []
	pair[0].attack_complete.connect(func(): completions.append(true))
	board.playback.phase_started.connect(func(_index, phase):
		if phase.name == "ability":
			pair[1].free())
	EventBus.execute_turn_requested.emit()
	await pair[0].attack_beginning
	await tests.get_tree().process_frame
	pair[0].sprite.stop()
	await tests.get_tree().create_timer(0.15).timeout
	var resumed := board.turn_number == 2
	if not resumed:
		pair[0].sprite.play("attack")
		await board.turn_presented
	await tests.get_tree().process_frame
	var restored := board.get_all_units()
	pair[0].sprite.animation_finished.emit()
	var ok := resumed and completions.is_empty() and restored.size() == 2 and restored[0].health == 3 \
		and restored[1].health == 3 and board.match_session.history().size() == 1
	board.free()
	if ok:
		tests._pass("Missing actor and interrupted attack recover from recorded checkpoints")
	else:
		tests._fail("Playback must recover without waiting for a stopped attack")
	return ok


static func _resync(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0]}]},
	]})
	var result := board.match_session.submit({"blue": [
		{"unit_id": 1, "action_key": "attack_short", "path": [], "end_point": [1, 0]}]})
	var view := PlayerTurnView.prepare(result, "blue")
	var actor := board.get_all_units()[0]
	var late := []
	actor.death_animation_complete.connect(func(): late.append(true))
	board.playback.play(board, view)
	var overlap := await board.playback.play(board, view)
	await actor.attack_beginning
	await tests.get_tree().process_frame
	actor.health = 0
	board.playback.abort()
	await board.playback.finished
	var prior_hp := board.get_all_units()[1].health
	board.apply_display_state(view.starting_state)
	await tests.get_tree().create_timer(2.1).timeout
	var ok := not overlap and prior_hp == 4 and late.is_empty() and actor.visible and actor.health == 4 \
		and actor.sprite.animation == &"idle" and board.get_all_units()[1].health == 4
	board.free()
	if ok:
		tests._pass("Abort releases playback for resync without applying the obsolete final position")
	else:
		tests._fail("Overlapping or aborted playback affected the replacement board")
	return ok


static func _visible_effects(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [
			{"def_path": MARINE, "cell": [1, 0], "health": 2, "max_health": 4},
			{"def_path": "res://src/unit/definitions/medic.tres", "cell": [1, -1], "energy": 4},
			{"def_path": "res://src/unit/definitions/scout.tres", "cell": [0, 0]}]},
		{"name": "red", "units": [
			{"def_path": "res://src/unit/definitions/hydralisk.tres", "cell": [2, 0], "health": 4, "max_health": 4}]},
	]})
	var actors := board.get_all_units()
	_order(actors[0], "attack_short", Vector2(2, 0))
	_order(actors[1], "heal_adjacent", Vector2(1, 0))
	_order(actors[2], "attack_ray", Vector2(2, 0), [Vector2(1, 0)])
	_order(actors[3], "attack_hydralisk", Vector2(1, 0))
	var effects := []
	var observe := func(node: Node):
		if node.scene_file_path.ends_with("target_damage_effect.tscn") or node.scene_file_path.ends_with("heal_effect.tscn"):
			effects.append(node.scene_file_path.get_file())
	tests.get_tree().node_added.connect(observe)
	var checkpoints := []
	board.playback.phase_finished.connect(func(_i, phase):
		if phase.name in ["ability", "end of turn"]:
			var marine: Unit = board.get_node("blue").get_child(0)
			checkpoints.append([phase.name, marine.get_effects_display_text(), marine.get_disabled_action_types().size()])
	)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var live := effects.duplicate()
	effects.clear()
	EventBus.replay_turn_requested.emit(1)
	await EventBus.replay_finished
	tests.get_tree().node_added.disconnect(observe)
	var expected := [["ability", "Stun (1)", 0], ["end of turn", "Stun (1)", Actions.ACTION_ORDER.size()]]
	var ok := live.count("target_damage_effect.tscn") == 2 and live.count("heal_effect.tscn") == 1 \
		and effects == live and checkpoints == expected + expected and actors[1].energy == 3
	board.free()
	if not ok:
		tests._fail("Visible impacts, healing and stun must agree in live and replay: %s %s %s" % [live, effects, checkpoints])
	else:
		tests._pass("Scout and Hydralisk impacts, Medic healing and next-turn stun agree in live and replay")
	return ok

static func _mid_move_sight(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [
			{"def_path": MARINE, "cell": [3, 0]}, {"def_path": MARINE, "cell": [4, 0]}]},
	]})
	var result := board.match_session.submit({
		"blue": [{"unit_id": 1, "action_key": "move_short", "path": [[0, 0], [1, 0]], "end_point": [0, 0]}],
		"red": [{"unit_id": 3, "action_key": "move_short", "path": [[4, 0], [3, 0]], "end_point": [2, 0]}],
	})
	var view := PlayerTurnView.prepare(result, "blue")
	var observations := [[], []]
	var observe := func():
		var trace: Array = observations[int(board.replaying)]
		var enemy_ids := []
		for enemy in board.get_node("red").get_children():
			if enemy.visible:
				enemy_ids.append(enemy.get_meta("unit_id"))
		if trace.is_empty() or trace.back() != enemy_ids:
			trace.append(enemy_ids)
	tests.get_tree().process_frame.connect(observe)
	await board.play_resolved_turn(PlayerTurnView.to_dict(view), view.final_state.merged({
		"game_id": result.match_id, "instance_id": result.instance_id}))
	observe.call()
	EventBus.replay_turn_requested.emit(1)
	await EventBus.replay_finished
	tests.get_tree().process_frame.disconnect(observe)
	board.free()
	var expected := [[], [2, 3], [3]]
	if observations != [expected, expected]:
		tests._fail("Live and replay show contacts only while in sight during movement: %s" % [observations])
		return false
	tests._pass("Stationary contact and entering mover follow the observer in live and replay")
	return true

static func _recover_roster(tests: Node) -> bool:
	var board := UnitsContainer.new()
	tests.add_child(board)
	board.apply_scenario({"groups": [
		{"name": "blue", "units": [{"def_path": MARINE, "cell": [0, 0]}]},
		{"name": "red", "units": [{"def_path": MARINE, "cell": [1, 0]}]},
	]})
	var pair := board.get_all_units()
	var observed := []
	_order(pair[0], "attack_short", pair[1].cell)
	_order(pair[1], "reload", pair[1].cell)
	board.playback.phase_started.connect(func(_index, phase):
		if phase.name == "ability":
			board.add_display_unit("red", {"unit_id": 23, "def_path": MARINE, "cell": [0, 1]})
			pair[0].active_effects.append(UnitEffect.new())
			board.get_node("blue").set_meta("resource_inventory", {"people": 9}))
	pair[0].attack_beginning.connect(func(_cue):
		observed.append([board.get_all_units().size(), pair[0].active_effects.size(),
			board.get_node("blue").get_meta("resource_inventory")]))
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	board.free()
	if observed != [[2, 0, {}]]:
		tests._fail("Restore extra actors, effects and inventory before an attack: %s" % [observed])
		return false
	tests._pass("Divergent roster, effects and inventory restored before animation")
	return true
