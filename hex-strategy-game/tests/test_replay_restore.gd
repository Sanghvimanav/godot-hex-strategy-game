extends RefCounted
## Regression tests for replay restore when eliminated units were removed from scene.

const UnitsContainer = preload("res://src/battle/nodes/units/units.gd")

static func run_all(tests: Node) -> bool:
	var ok := _test_stacked_opening(tests)
	ok = await _test_fast_move_playback(tests, false, true) and ok
	ok = await _test_fast_move_playback(tests, false) and ok
	ok = await _test_fast_move_playback(tests, true) and ok
	ok = _test_restore_before_state_recreates_missing_unit(tests) and ok
	ok = _test_replay_actions_resolve_unit_by_stable_id(tests) and ok
	ok = _test_serialize_recording_actions_data_only(tests) and ok
	ok = _test_replay_actions_support_server_ac_dictionary(tests) and ok
	ok = _test_replay_history_stores_multiple_turns(tests) and ok
	ok = _test_replay_history_respects_capacity(tests) and ok
	ok = _test_apply_scenario_uses_health_and_energy_overrides(tests) and ok
	ok = _test_replay_summary_panel_stays_open(tests) and ok
	ok = _test_replay_summary_lines_group_by_phase_and_mark_cancelled(tests) and ok
	ok = _test_replay_summary_filters_hidden_units_by_visibility(tests) and ok
	ok = await _test_restored_unit_stays_visible(tests) and ok
	ok = await _test_later_death_completes_once(tests) and ok
	ok = await _test_resync_revives_hidden_unit(tests) and ok
	return ok

static func _test_fast_move_playback(tests: Node, legacy: bool, detailed := false) -> bool:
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

static func _sample_before_state(unit_id: int, cell: Vector2) -> Dictionary:
	return {
		unit_id: {
			"unit_id": unit_id,
			"group_name": "zerg",
			"def_path": "res://src/unit/definitions/zergling.tres",
			"unit_name": "Zergling",
			"cell": cell,
			"health": 3,
			"max_health": 3,
			"max_energy": 0,
			"effects": [],
		}
	}

static func _test_restore_before_state_recreates_missing_unit(tests: Node) -> bool:
	tests._log("test_replay_restore: restore_before_state recreates eliminated units")
	var container := _make_container()
	tests.add_child(container)
	var target_cell := Vector2(2, -1)
	container._restore_before_state(_sample_before_state(5001, target_cell))
	var restored = container._find_unit_by_stable_id(5001)
	if restored == null:
		tests._fail("expected _restore_before_state to recreate missing unit")
		container.free()
		return false
	if not HexGrid.cell_equal(restored.cell, target_cell):
		tests._fail("restored unit cell should match before_state")
		container.free()
		return false
	if restored.health != 3:
		tests._fail("restored unit health should match before_state")
		container.free()
		return false
	tests._pass("restore_before_state recreates eliminated units")
	container.free()
	return true

static func _test_replay_actions_resolve_unit_by_stable_id(tests: Node) -> bool:
	tests._log("test_replay_restore: replay actions resolve using unit_id fallback")
	var container := _make_container()
	tests.add_child(container)
	var target_cell := Vector2(1, 0)
	container._restore_before_state(_sample_before_state(7001, target_cell))
	var recording_actions: Array = [{
		"type": "move",
		"unit_id": 7001,
		"unit": null,
		"path": [target_cell, Vector2(0, 0)],
	}]
	var actions_by_type: Dictionary = container._build_replay_actions_by_type(recording_actions)
	var move_entries: Array = actions_by_type.get("move", [])
	if move_entries.size() != 1:
		tests._fail("expected move replay entry to be built from unit_id fallback")
		container.free()
		return false
	var replay_unit = move_entries[0].get("unit")
	if replay_unit == null or int(replay_unit.get_meta("unit_id", 0)) != 7001:
		tests._fail("replay move entry should bind to restored unit by unit_id")
		container.free()
		return false
	tests._pass("replay actions resolve using unit_id fallback")
	container.free()
	return true

static func _test_serialize_recording_actions_data_only(tests: Node) -> bool:
	tests._log("test_replay_restore: recording actions serialize to data-only format")
	var container := _make_container()
	tests.add_child(container)
	container._restore_before_state(_sample_before_state(8001, Vector2(0, 0)))
	var unit = container._find_unit_by_stable_id(8001)
	if unit == null:
		tests._fail("expected fixture unit for serialization test")
		container.free()
		return false
	var defs: Array = Actions.get_ability_definitions_for_action("attack_short")
	if defs.is_empty():
		tests._fail("expected attack_short definitions to exist")
		container.free()
		return false
	var ac = defs[0].to_action_instance(unit)
	var raw_actions: Array = [{ "type": "ability", "unit": unit, "ac": ac }]
	var serialized: Array = container._serialize_recording_actions(raw_actions)
	if serialized.size() != 1:
		tests._fail("expected one serialized action")
		container.free()
		return false
	var entry: Dictionary = serialized[0]
	if entry.has("unit") or entry.has("ac"):
		tests._fail("serialized replay action should not contain runtime object references")
		container.free()
		return false
	if int(entry.get("unit_id", 0)) != 8001:
		tests._fail("serialized action should include stable unit_id")
		container.free()
		return false
	if str(entry.get("action_key", "")) != "attack_short":
		tests._fail("serialized action should keep action_key")
		container.free()
		return false
	if not entry.has("end_point"):
		tests._fail("serialized action should include end_point")
		container.free()
		return false
	tests._pass("recording actions serialize to data-only format")
	container.free()
	return true

static func _test_replay_actions_support_server_ac_dictionary(tests: Node) -> bool:
	tests._log("test_replay_restore: replay builder supports server-style dictionary ac payload")
	var container := _make_container()
	tests.add_child(container)
	container._restore_before_state(_sample_before_state(8101, Vector2(0, 0)))
	var recording_actions: Array = [{
		"type": "ability",
		"unit_id": 8101,
		"action_key": "attack_short",
		"ac": { "path": [[0, 0]], "end_point": [1, 0] }
	}]
	var actions_by_type: Dictionary = container._build_replay_actions_by_type(recording_actions)
	var ability_entries: Array = actions_by_type.get("ability", [])
	if ability_entries.size() != 1:
		tests._fail("expected one reconstructed ability entry")
		container.free()
		return false
	var ac = ability_entries[0].get("ac")
	if not (ac is ActionInstance):
		tests._fail("reconstructed entry should include ActionInstance")
		container.free()
		return false
	if ac.path.size() != 1 or not HexGrid.cell_equal(ac.path[0], Vector2(0, 0)):
		tests._fail("reconstructed ability path should come from dictionary ac.path")
		container.free()
		return false
	if not HexGrid.cell_equal(ac.end_point, Vector2(1, 0)):
		tests._fail("reconstructed ability end_point should come from dictionary ac.end_point")
		container.free()
		return false
	tests._pass("replay builder supports server-style dictionary ac payload")
	container.free()
	return true

static func _test_replay_history_stores_multiple_turns(tests: Node) -> bool:
	tests._log("test_replay_restore: replay history stores multiple turns")
	var container := _make_container()
	tests.add_child(container)
	container._store_replay_recording_for_turn(1, { "actions": [] })
	container._store_replay_recording_for_turn(2, { "actions": [] })
	container._store_replay_recording_for_turn(3, { "actions": [] })
	var turn_numbers: Array = container._get_replay_turn_numbers()
	if turn_numbers.size() != 3:
		tests._fail("expected three replay turns in history")
		container.free()
		return false
	if int(turn_numbers[0]) != 1 or int(turn_numbers[1]) != 2 or int(turn_numbers[2]) != 3:
		tests._fail("expected replay history order [1,2,3], got %s" % [turn_numbers])
		container.free()
		return false
	var turn2_entry: Dictionary = container._get_replay_history_entry(2)
	if int(turn2_entry.get("turn", 0)) != 2:
		tests._fail("expected to resolve turn 2 replay entry")
		container.free()
		return false
	var fallback_entry: Dictionary = container._get_replay_history_entry(999)
	if int(fallback_entry.get("turn", 0)) != 3:
		tests._fail("unknown turn should fall back to latest replay turn")
		container.free()
		return false
	tests._pass("replay history stores multiple turns")
	container.free()
	return true

static func _test_replay_history_respects_capacity(tests: Node) -> bool:
	tests._log("test_replay_restore: replay history enforces max turn window")
	var container := _make_container()
	tests.add_child(container)
	var max_history: int = UnitsContainer.MAX_REPLAY_TURN_HISTORY
	for turn_idx in range(1, max_history + 3):
		container._store_replay_recording_for_turn(turn_idx, { "actions": [] })
	var turn_numbers: Array = container._get_replay_turn_numbers()
	if turn_numbers.size() != max_history:
		tests._fail("expected replay history size %d, got %d" % [max_history, turn_numbers.size()])
		container.free()
		return false
	var expected_first_turn: int = 3
	if int(turn_numbers[0]) != expected_first_turn:
		tests._fail("expected oldest retained replay turn %d, got %d" % [expected_first_turn, int(turn_numbers[0])])
		container.free()
		return false
	var expected_last_turn: int = max_history + 2
	if int(turn_numbers[turn_numbers.size() - 1]) != expected_last_turn:
		tests._fail("expected latest retained replay turn %d, got %d" % [expected_last_turn, int(turn_numbers[turn_numbers.size() - 1])])
		container.free()
		return false
	tests._pass("replay history enforces max turn window")
	container.free()
	return true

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

static func _test_replay_summary_lines_group_by_phase_and_mark_cancelled(tests: Node) -> bool:
	tests._log("test_replay_restore: replay summary groups submitted actions by phase and marks cancelled actions")
	var container := _make_container()
	tests.add_child(container)
	var replay_recording := {
		"summary": [
			{
				"unit_id": 2,
				"unit_name": "Zergling",
				"action_key": "fast_move",
				"action_name": "Move",
				"action_type": "fast move",
				"cancelled": false
			},
			{
				"unit_id": 1,
				"unit_name": "Marine",
				"action_key": "attack_short",
				"action_name": "Attack",
				"action_type": "ability",
				"cancelled": true,
				"cancelled_reason": "eliminated_before_phase"
			}
		],
		"died_ids": [1],
		"before_state": {
			1: {"health": 1, "unit_name": "Marine"}
		},
		"damage_by_id": {1: 1}
	}
	var lines: Array = container._build_replay_summary_lines(replay_recording)
	if not lines.has("  Zergling: Move"):
		tests._fail("replay summary should include fast move submitted action line")
		container.free()
		return false
	if not lines.has("  Marine: Attack (cancelled: eliminated first)"):
		tests._fail("replay summary should mark eliminated-before-phase action as cancelled")
		container.free()
		return false
	var fast_move_idx: int = lines.find("Fast Move")
	var ability_idx: int = lines.find("Ability")
	if fast_move_idx < 0 or ability_idx < 0 or fast_move_idx >= ability_idx:
		tests._fail("replay summary should group lines by phase order (Fast Move before Ability)")
		container.free()
		return false
	tests._pass("replay summary groups by phase and marks cancelled actions")
	container.free()
	return true

static func _test_replay_summary_filters_hidden_units_by_visibility(tests: Node) -> bool:
	tests._log("test_replay_restore: replay summary hides hidden-unit actions when visibility filter is provided")
	var container := _make_container()
	tests.add_child(container)
	var replay_recording := {
		"summary": [
			{
				"unit_id": 1,
				"unit_name": "Marine",
				"action_name": "Attack",
				"action_type": "ability",
				"cancelled": false
			},
			{
				"unit_id": 2,
				"unit_name": "Zergling",
				"action_name": "Move",
				"action_type": "move",
				"cancelled": false
			}
		],
		"before_state": {
			1: {"health": 5, "unit_name": "Marine"},
			2: {"health": 3, "unit_name": "Zergling"}
		},
		"damage_by_id": {1: 2, 2: 1},
		"died_ids": []
	}
	var visible_unit_ids := {1: true}
	var lines: Array = container._build_replay_summary_lines(replay_recording, visible_unit_ids)
	if not lines.has("  Marine: Attack"):
		tests._fail("replay summary should include visible unit action")
		container.free()
		return false
	if lines.has("  Zergling: Move"):
		tests._fail("replay summary should hide hidden unit action")
		container.free()
		return false
	if lines.has("Move"):
		tests._fail("replay summary should not include hidden-only phase headers")
		container.free()
		return false
	var has_visible_damage_line := false
	for line in lines:
		var s: String = str(line)
		if s.begins_with("  Marine: 5 HP"):
			has_visible_damage_line = true
		if s.begins_with("  Zergling: 3 HP"):
			tests._fail("replay summary should hide hidden unit damage details")
			container.free()
			return false
	if not has_visible_damage_line:
		tests._fail("replay summary should keep visible unit damage details")
		container.free()
		return false
	tests._pass("replay summary hides hidden-unit actions when visibility filter is provided")
	container.free()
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
		{"unit_id": 42, "cell": [0, 0], "health": 1},
	]}]})
	var ok := unit.visible and unit.is_active
	container.free()
	if not ok:
		tests._fail("resync must show a living friendly unit after its death animation")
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
