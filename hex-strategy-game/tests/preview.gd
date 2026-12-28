extends Node

var network_requested := false


func _ready() -> void:
	call_deferred("_run")


func _run() -> void:
	var root := OS.get_environment("OFFLINE_TEST_ROOT")
	if root.is_empty() or not OS.get_user_data_dir().begins_with(root + "/"):
		return _fail("Expected isolated settings")
	if "dummy" in OS.get_cmdline_user_args():
		var settings := LlmAiSettings.new()
		settings.api_key = "dummy"
		settings.model = ""
		if settings.save_to_disk() != OK:
			return _fail("Cannot prepare dummy fixture")
	EventBus.llm_planning_status.connect(func(status, _detail):
		if status != "idle":
			network_requested = true
	)
	Scenarios.select_scenario("default")
	var picker = preload("res://src/battle/scenario_picker.tscn").instantiate()
	add_child(picker)
	picker.find_child("offline_opponent").button_pressed = true
	var variant := picker.find_child("offline_variant") as OptionButton
	var budget := picker.find_child("offline_budget") as OptionButton
	if variant == null or budget == null or variant.selected != 0 or budget.selected != 1:
		return _fail("Expected Balanced Normal default")
	var balanced := PureStateArenaSuite.agent_settings("balanced")
	for preview in [false, true]:
		balanced.selective_depth = preview
		if preload("res://src/battle/ai/local_opponent.gd").settings(preview) != balanced:
			return _fail("Local settings drifted from Arena Balanced")
	_select(variant, 1)
	for index in range(4):
		_select(budget, index)
		var scenario := Scenarios.get_selected_scenario()
		if not scenario.offline_preview or scenario.budget_ms != [100, 500, 2000, 5000][index]:
			return _fail("Preview setting lost")
	await get_tree().process_frame
	await get_tree().process_frame
	for control in [variant, budget, picker.find_child("start_btn")]:
		if not control.is_visible_in_tree() or not get_viewport().get_visible_rect().encloses(control.get_global_rect()):
			return _fail("Clipped " + control.name)
	picker.free()
	Scenarios.set_player_group("zerg")
	var battle = preload("res://src/battle/battle.tscn").instantiate()
	add_child(battle)
	var resolved := []
	battle.get_node("OfflineMatch").turn_resolved.connect(func(_turn, _state, _actions, decision, _outcome):
		resolved.append(decision)
	)
	var unit: Unit = battle.units.current_unit
	EventBus.action_key_selected.emit(unit.def.get_move_action_keys_resolved().back())
	EventBus.execute_turn_requested.emit()
	for frame in range(400):
		await get_tree().process_frame
		if not resolved.is_empty():
			break
	battle.free()
	if resolved.size() != 1 or resolved[0].budget_ms != 5000 or not resolved[0].settings.selective_depth:
		return _fail("Preview lost in battle")
	if "measure" in OS.get_cmdline_user_args() and not await _measure():
		return _fail("Budget or settings failed")
	if not await _arena():
		return _fail("Arena preview failed")
	if network_requested:
		return _fail("Attempted LLM planning")
	print("PASS preview")
	get_tree().quit()


func _select(option: OptionButton, index: int) -> void:
	option.select(index)
	option.item_selected.emit(index)


func _fail(reason: String) -> void:
	push_error(reason)
	get_tree().quit(1)


func _measure() -> bool:
	var inputs := []
	for seat in ["terran", "zerg"]:
		Scenarios.select_scenario("default")
		Scenarios.set_player_group(seat)
		Scenarios.offline_opponent = true
		Scenarios.offline_preview = true
		var battle = preload("res://src/battle/battle.tscn").instantiate()
		add_child(battle)
		var world: Dictionary = battle.units._build_game_state_from_scene()
		world.hex_radius = battle.hex_map.hex_radius
		battle.free()
		inputs.append([world, seat])
		var arena := ArenaPlaytestScenario.build(1701, seat)
		world = arena.arena_playtest.initial_state
		world.command_hexes = arena.arena_playtest.command_hexes_preview
		inputs.append([world, seat])
	var settings := preload("res://src/battle/ai/local_opponent.gd").settings(true)
	for ms in [100, 500, 2000, 5000]:
		var timings := []
		var stages := [0, 0, 0]
		var early := 0
		for sample in inputs:
			var ai := "terran" if sample[1] == "zerg" else "zerg"
			for trial in range(6):
				var planner = preload("res://src/battle/ai/interruptible_planner.gd").new()
				planner.start(sample[0], "test", 1, ai, sample[1], settings, ms)
				var cutoff: int = Time.get_ticks_usec() + ms * 1000
				while trial > 0 and Time.get_ticks_usec() < cutoff:
					if trial > 1 and planner.completed_stage() == 2:
						break
					await get_tree().process_frame
				var result: Dictionary = planner.commit("test", 1)
				if result.completed_usec > ms * 1000 or not result.settings.selective_depth or result.actions.is_empty():
					return false
				if trial == 0:
					if not result.early_submit:
						return false
					continue
				if trial == 1 and result.early_submit:
					return false
				early += int(result.early_submit)
				stages[result.completed_stage] += 1
				timings.append(result.completed_usec)
		timings.sort()
		print(ms, " p50/p95 us ", timings[9], "/", timings[18], " stages ", stages, " early ", early)
	return true


func _arena() -> bool:
	var picker = preload("res://src/battle/arena_playtest_picker.tscn").instantiate()
	add_child(picker)
	var variants := picker.find_children("*", "OptionButton", true, false)
	if variants.size() != 5 or variants[2].get_item_text(0) != "Handwritten" or variants[3].selected != 0:
		return false
	_select(variants[2], 3)
	var budget: OptionButton = variants[4]
	if budget.selected != 1 or budget.item_count != 4 or not variants[3].disabled:
		return false
	await get_tree().process_frame
	await get_tree().process_frame
	for control in picker.find_children("*", "Button", true, false):
		if control.is_visible_in_tree() and not get_viewport().get_visible_rect().encloses(control.get_global_rect()):
			return false
	picker.free()
	Engine.time_scale = 12
	for seat in ["zerg", "terran"]:
		var scenario := ArenaPlaytestScenario.build(1701, seat, "fast", PureStateArenaSuite.DEFAULT_MAP_PROFILE, "fast", "selective_preview")
		if scenario.is_empty() or scenario.arena_playtest.agent_profile != "balanced" or scenario.arena_playtest.evaluator != "handwritten":
			return false
		scenario.arena_playtest.max_turns = 2
		Scenarios.available_scenarios.append(scenario)
		Scenarios.select_scenario(scenario.id)
		Scenarios.set_player_group(seat)
		var battle = preload("res://src/battle/battle.tscn").instantiate()
		add_child(battle)
		var units: UnitsContainer = battle.units
		var results := []
		battle.get_node("ArenaPlaytestController").turn_committed.connect(func(decision, state):
			results.append([decision, state])
		)
		if units.offline_match == null:
			return false
		var turns := []
		units.offline_match.turn_resolved.connect(func(_turn, _state, actions, decision, _outcome):
			turns.append([actions.duplicate(true), decision.duplicate(true)])
		)
		var world: Dictionary = scenario.arena_playtest.initial_state
		world.command_hexes = scenario.arena_playtest.command_hexes_preview
		for turn in [1, 2]:
			for step in range(20):
				var unit := units.current_unit
				if unit == null:
					break
				if unit.get_parent().name != seat:
					return false
				EventBus.action_key_selected.emit(unit.def.get_move_action_keys_resolved().back())
			EventBus.planning_complete.emit()
			EventBus.planning_started.emit()
			if turn == 2:
				var until := Time.get_ticks_usec() + 500000
				while Time.get_ticks_usec() < until:
					await get_tree().process_frame
			EventBus.execute_turn_requested.emit()
			EventBus.execute_turn_requested.emit()
			for frame in range(400):
				await get_tree().process_frame
				if turns.size() == turn:
					break
			if results.size() != turn or turns.size() != turn:
				return false
			var choice: Dictionary = turns.back()[1]
			if not choice.settings.selective_depth or choice.early_submit != (turn == 1) or choice.budget_ms != 500:
				return false
			if turn == 2 and choice.completed_stage == 0:
				return false
			world = PureStateSimulator.simulate_turn(world, turns.back()[0]).next_state
			if turn == 1:
				world.turn = 2
			var history := units.match_session.history()
			if history.size() != turn or history.back().orders != turns.back()[0] or history.back().diagnostics != choice.diagnostics:
				return false
			if results.back()[1] != world or units.match_session.state() != world or history.back().outcome != results.back()[0]:
				return false
		if results.back()[0].status != "turn_limit" or results.back()[0].draw:
			return false
		battle.free()
		Scenarios.available_scenarios.pop_back()
	return true
