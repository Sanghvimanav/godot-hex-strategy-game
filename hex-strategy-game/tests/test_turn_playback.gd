extends RefCounted

const MARINE := "res://src/unit/definitions/marine.tres"


static func run_all(tests: Node) -> bool:
	var ok := await _mutual_kill(tests, 0)
	ok = await _mutual_kill(tests, 1) and ok
	ok = await _contact(tests) and ok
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
	board.playback.phase_finished.connect(func(_i, phase):
		checkpoints.append([phase.name, actors[1].cell, actors[1].health, actors[0].health])
		if phase.name == "fast move":
			actors[2].global_position = actors[0].global_position)
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var ok := checkpoints.has(["fast ability", Vector2(1, 0), 2, 1]) \
		and checkpoints.has(["move", Vector2(2, 0), 2, 1]) \
		and board.turn_number == 2 and board.battle_phase == BattlePhase.Phase.PLANNING
	board.free()
	if not ok:
		tests._fail("Passive contact must precede ordinary movement: %s" % [checkpoints])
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
	actors[2].attack_beginning.connect(func(_ac): cues.append("shot"))
	actors[0].death_animation_complete.connect(func(): cues.append("death"))
	board.playback.phase_finished.connect(func(_i, phase):
		if phase.name == "ability":
			cues.append([phase.totals.get(1), actors[0].health, actors[1].energy]))
	EventBus.execute_turn_requested.emit()
	await board.turn_presented
	await tests.get_tree().process_frame
	var ok: bool = cues == [[{"damage": 1, "healing": 1}, 1, 3]] \
		and not board.get_node("red").get_child(0).visible
	board.free()
	if not ok:
		tests._fail("Hidden shot and healing offset without a death or source cue: %s" % [cues])
	else:
		tests._pass("Hidden shot and healing offset without a death or source cue")
	return ok
