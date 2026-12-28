extends RefCounted
## Regression tests for replay restore when eliminated units were removed from scene.

const UnitsContainer = preload("res://src/battle/nodes/units/units.gd")

static func run_all(tests: Node) -> bool:
	var ok := _test_stacked_opening(tests)
	ok = await _test_fast_move_playback(tests, false, true) and ok
	ok = await _test_fast_move_playback(tests, false) and ok
	ok = await _test_fast_move_playback(tests, true) and ok
	ok = await _test_fast_move_playback(tests, true, false, true) and ok
	ok = _test_apply_scenario_uses_health_and_energy_overrides(tests) and ok
	ok = _test_replay_summary_panel_stays_open(tests) and ok
	ok = await _test_restored_unit_stays_visible(tests) and ok
	ok = await _test_later_death_completes_once(tests) and ok
	ok = await _test_resync_revives_hidden_unit(tests) and ok
	return ok

static func _test_fast_move_playback(tests: Node, legacy: bool, detailed := false, ambiguous := false) -> bool:
	var container := _make_container()
	tests.add_child(container)
	var state := {"groups": [
		{"name": "terran", "units": [
			{"unit_id": 1, "def_path": "res://src/unit/definitions/scout.tres", "cell": [0, 0], "health": 3, "max_health": 3},
			{"unit_id": 2, "def_path": "res://src/unit/definitions/scout.tres", "cell": [1, 0], "health": 3, "max_health": 3},
		]},
		{"name": "zerg", "units": [
			{"unit_id": 3, "def_path": "res://src/unit/definitions/zergling.tres", "cell": [0, 0], "health": 3, "max_health": 3},
		]},
	]}
	container.apply_multiplayer_state(state)
	state.groups[0].units[0].health = 1
	container.apply_server_state(state)
	var origin: Unit = container.get_node("terran").get_child(0)
	var destination: Unit = container.get_node("terran").get_child(1)
	var zergling: Unit = container.get_node("zerg").get_child(0)
	var orders := {
		"terran": [{"unit_id": 2, "action_key": "move_short", "path": [[1, 0]], "end_point": [2, 0]}],
		"zerg": [{"unit_id": 3, "action_key": "fast_move", "path": [[0, 0]], "end_point": [1, 0]}],
	}
	var result: Dictionary
	if detailed:
		var turn := MatchSession.new(state, "match", "first").submit(orders)
		result = PlayerTurnView.to_dict(PlayerTurnView.prepare(turn, "terran"))
		state = turn.final_state.merged({"game_id": "match", "instance_id": "first"})
	else:
		result = ServerTurnExecutor.execute_turn(state, orders)
	if ambiguous:
		result.erase("summary")
	if legacy:
		# Older hosts collapsed every movement phase into "move".
		for action in result.actions:
			action.erase("movement_phase")
	else:
		# Playback must also work without the optional submitted-orders summary.
		result.erase("summary")
	var moves := []
	container.playback.phase_finished.connect(func(_i, phase):
		if phase.name.ends_with("move"):
			moves.append([phase.name, container.get_node("zerg").get_child(0).cell, container.get_node("terran").get_child(1).cell])
	)
	await container.play_resolved_turn(result, state)
	var ok := origin.visible and origin.health == 1 and destination.health == 2 \
		and destination.cell == Vector2(2, 0) and zergling.cell == Vector2(1, 0)
	if not ok:
		tests._fail("Fast Move must hit the destination Scout before its ordinary move and spare the origin Scout")
	else:
		tests._pass("Fast Move hits the destination before ordinary movement")
	var lines: Array = []
	var attack_cells: Array = []
	var expected := [["fast move", Vector2(1, 0), Vector2(1, 0)], ["move", Vector2(1, 0), Vector2(2, 0)]]
	if ambiguous:
		container.free()
		if not moves.is_empty():
			tests._fail("Unknown movement timing must be omitted while reconciling the final snapshot")
			return false
		return ok
	if moves != expected:
		tests._fail("Live playback must preserve movement timing: %s" % [moves])
		container.free()
		return false
	moves.clear()
	var on_summary := func(summary, _title): lines.assign(summary)
	EventBus.show_replay_summary.connect(on_summary)
	container.playback.phase_started.connect(func(_index, phase):
		if phase.name == "fast ability":
			var actor: Unit = container.get_node("zerg").get_child(0)
			actor.attack_beginning.connect(func(_ac): attack_cells.append(actor.cell))
	)
	EventBus.replay_turn_requested.emit(1)
	await EventBus.replay_finished
	EventBus.show_replay_summary.disconnect(on_summary)
	if moves != expected or attack_cells != ([Vector2(1, 0)] if detailed else []) or not lines.has("Fast Move") \
			or not "Scout #2 · 3 HP → 2" in str(lines) or "eliminated" in str(lines):
		tests._fail("Replay should show only recorded movement, confirmed strikes and HP: %s %s" % [attack_cells, lines])
		ok = false
	else:
		tests._pass("Replay preserves Fast Move and only reports confirmed HP changes")
	container.free()
	return ok

static func _make_container() -> UnitsContainer:
	var container := UnitsContainer.new()
	var player := Node2D.new()
	player.name = "terran"
	container.add_child(player)
	var opponent := Node2D.new()
	opponent.name = "zerg"
	container.add_child(opponent)
	return container

static func _test_apply_scenario_uses_health_and_energy_overrides(tests: Node) -> bool:
	tests._log("test_replay_restore: apply_scenario applies unit energy overrides (medic + excavator)")
	var container := _make_container()
	tests.add_child(container)
	var scenario := {
		"groups": [
			{
				"name": "terran",
				"units": [
					{"def_path": "res://src/unit/definitions/medic.tres", "cell": Vector2i(0, 0), "energy": 2},
					{"def_path": "res://src/unit/definitions/excavator.tres", "cell": Vector2i(1, 0), "energy": 1},
				]
			},
			{"name": "zerg", "ai": true, "units": []},
		]
	}
	container.apply_scenario(scenario)
	var player_group := container.get_node_or_null("terran")
	if player_group == null:
		tests._fail("player group should exist after apply_scenario")
		container.free()
		return false
	var medic: Unit = null
	var excavator: Unit = null
	for child in player_group.get_children():
		if not child is Unit:
			continue
		if child.def and child.def.resource_path == "res://src/unit/definitions/medic.tres":
			medic = child
		elif child.def and child.def.resource_path == "res://src/unit/definitions/excavator.tres":
			excavator = child
	if medic == null or excavator == null:
		tests._fail("apply_scenario should spawn medic and excavator")
		container.free()
		return false
	if medic.energy != 2:
		tests._fail("medic energy override should be 2, got %s" % medic.energy)
		container.free()
		return false
	if excavator.energy != 1:
		tests._fail("excavator energy override should be 1, got %s" % excavator.energy)
		container.free()
		return false
	tests._pass("apply_scenario applies unit energy overrides")
	container.free()
	return true

static func _test_replay_summary_panel_stays_open(tests: Node) -> bool:
	tests._log("test_replay_restore: replay summary panel remains available after playback")
	var panel_scene := load("res://src/battle/replay_summary_panel.tscn") as PackedScene
	if panel_scene == null:
		tests._fail("expected replay_summary_panel scene to load")
		return false
	var panel := panel_scene.instantiate() as PanelContainer
	tests.add_child(panel)
	if panel.visible:
		tests._fail("replay summary panel should start hidden")
		panel.free()
		return false
	EventBus.show_replay_summary.emit(["Marine: Attack"], "Turn 2 actions")
	if not panel.visible:
		tests._fail("replay summary panel should become visible when summary is shown")
		panel.free()
		return false
	EventBus.replay_finished.emit()
	EventBus.turn_changed.emit(3)
	if not panel.visible:
		tests._fail("replay summary panel should remain open when replay finishes")
		panel.free()
		return false
	tests._pass("replay summary panel remains available after playback")
	panel.free()
	return true

static func _test_restored_unit_stays_visible(tests: Node) -> bool:
	var unit := preload("res://src/unit/unit.tscn").instantiate() as Unit
	unit.def = preload("res://src/unit/definitions/marine.tres")
	unit.starting_cell = Vector2i.ZERO
	tests.add_child(unit)
	var completions := []
	unit.death_animation_complete.connect(func(): completions.append(true))
	unit.health = 0
	unit.restore_state(Vector2.ZERO, 1)
	await tests.get_tree().create_timer(2.2).timeout
	var ok := unit.visible and unit.is_active and completions.is_empty()
	unit.free()
	if not ok:
		tests._fail("a previous death must not hide a restored unit or signal completion")
		return false
	tests._pass("a restored unit stays visible after the death timeout")
	return true

static func _test_later_death_completes_once(tests: Node) -> bool:
	var unit := preload("res://src/unit/unit.tscn").instantiate() as Unit
	unit.def = preload("res://src/unit/definitions/marine.tres")
	unit.starting_cell = Vector2i.ZERO
	tests.add_child(unit)
	var completions := []
	unit.death_animation_complete.connect(func(): completions.append(true))
	# Force both deaths to rely on their timeouts instead of finishing animation.
	unit.sprite.speed_scale = 0.0
	unit.health = 0
	unit.restore_state(Vector2.ZERO, 1)
	await tests.get_tree().create_timer(1.0).timeout
	unit.health = 0
	await tests.get_tree().create_timer(1.5).timeout
	var still_playing := unit.visible and completions.is_empty()
	await tests.get_tree().create_timer(0.8).timeout
	var completed_once := not unit.visible and completions.size() == 1
	unit.free()
	if not still_playing or not completed_once:
		tests._fail("a subsequent death must complete once on its own timeout")
		return false
	tests._pass("a subsequent death ignores the previous death timeout")
	return true

static func _test_resync_revives_hidden_unit(tests: Node) -> bool:
	var container := _make_container()
	tests.add_child(container)
	var unit := preload("res://src/unit/unit.tscn").instantiate() as Unit
	unit.def = preload("res://src/unit/definitions/marine.tres")
	unit.starting_cell = Vector2i.ZERO
	unit.set_meta("unit_id", 42)
	container.get_node("terran").add_child(unit)
	unit.sprite.speed_scale = 10.0
	unit.health = 0
	await unit.death_animation_complete
	await tests.get_tree().process_frame
	# The pipeline may finish after an earlier phase already completed a death.
	var deadline := tests.get_tree().create_timer(1.0)
	await container.play_resolved_turn({"actions": []}, {})
	if deadline.time_left <= 0.0:
		tests._fail("turn playback waited for an already completed death")
		container.free()
		return false
	container.apply_server_state({"groups": [{"name": "terran", "units": [
		{"unit_id": 42, "cell": [0, 0], "health": 1,
			"effects": [{"kind": "Stun", "duration": 1, "pending_first_tick": true}]},
	]}]})
	var ok := unit.visible and unit.is_active and unit.get_effects_display_text() == "Stun (1)" \
		and unit.get_disabled_action_types().is_empty()
	container.free()
	if not ok:
		tests._fail("resync must restore a living unit with a pending stun after its death animation")
		return false
	tests._pass("resync revives a hidden friendly unit")
	return true

static func _test_stacked_opening(tests: Node) -> bool:
	var container := _make_container()
	var hex_map := preload("res://src/maps/hex_map.gd").new()
	hex_map.name = "hex_map"
	tests.add_child(hex_map)
	tests.add_child(container)
	var scenario := {"hex_radius": 4, "command_hexes": {"terran": [4, 0], "zerg": [-4, 0]},
		"tile_resources": {"1,0": {"amount": 2, "max_amount": 3, "resource_type": "crystal"}},
		"groups": [
			{"name": "zerg", "units": []},
			{"name": "terran", "resources": {"crystal": 3}, "units": [
				{"def_path": "res://src/unit/definitions/medic.tres", "cell": Vector2i(1, 0),
					"health": 1, "energy": 2, "effects": [{"kind": "Stun", "duration": 2, "params": {}, "pending_first_tick": true}]},
				{"def_path": "res://src/unit/definitions/medic.tres", "cell": Vector2i(1, 0), "unit_id": 1},
			]},
	]}
	container.apply_scenario(scenario)
	var group := container.get_node("terran")
	var wounded: Unit = group.get_child(0)
	var other: Unit = group.get_child(1)
	var ok: bool = wounded.get_meta("unit_id", -1) == 2 and other.get_meta("unit_id", -1) == 1 \
		and wounded.health == 1 and wounded.energy == 2 and wounded.active_effects.size() == 1 \
		and wounded.active_effects[0].duration == 2 and other.health == 2 \
		and wounded.get_disabled_action_types().is_empty() and hex_map.get_tile_resource_state() == scenario.tile_resources
	var headless := MatchOpening.new(scenario).state()
	wounded.health = 2
	wounded.active_effects.clear()
	wounded.global_position = Vector2(200, 150)
	group.get_meta("resource_inventory").clear()
	group.move_child(other, 0)
	scenario.tile_resources.clear()
	hex_map.apply_tile_resource_state({"1,0": {"amount": 0}})
	var snapshot := container.opening.state()
	container.apply_multiplayer_state(snapshot)
	snapshot.groups.clear()
	var rebuilt: Unit = group.get_child(0)
	ok = ok and container.opening.state() == headless and headless.get("hex_radius") == 4 and hex_map.hex_radius == 4 \
		and headless.get("command_hexes") == scenario.command_hexes and headless.get("tile_resources", {}).has("1,0") \
		and headless.groups[1].units[0].cell == [1, 0] and rebuilt.cell == Vector2(1, 0) \
		and rebuilt.get_meta("unit_id") == 2 and rebuilt.health == 1 and rebuilt.active_effects.size() == 1 \
		and group.get_meta("resource_inventory") == {"crystal": 3} \
		and hex_map.get_tile_resource_state() == headless.tile_resources
	if not ok:
		tests._fail("Stacked units must retain distinct scenario identities and opening overrides")
	else:
		tests._pass("A rebuilt board preserves the headless scenario opening")
	container.free()
	hex_map.free()
	return ok
