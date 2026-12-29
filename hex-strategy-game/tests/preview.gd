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
	var variant := picker.find_child("offline_variant") as OptionButton
	var budget := picker.find_child("offline_budget") as OptionButton
	if variant == null or budget == null or variant.selected != 2 or not budget.disabled or budget.get_selected_id() != 5000:
		return _fail("Expected Sentinel Expert default")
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
	if not await _rollback():
		return _fail("Could not restore Balanced from the pickers")
	if not await _tactical():
		return _fail("Tactical checkpoint selection failed")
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
		var world: Dictionary = battle.units.match_session.state()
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
	if variants.size() != 5 or variants[2].get_item_text(0) != "Handwritten" or variants[3].get_item_metadata(variants[3].selected) != "vanguard_sentinel":
		return false
	var sentinel: int = variants[3].selected
	for variant in [1, 2]:
		_select(variants[2], 0)
		_select(variants[3], sentinel)
		if variants[2].selected != 0 or variants[3].selected != sentinel:
			push_error("Expected Handwritten Sentinel before switching to " + variants[2].get_item_text(variant))
			return false
		_select(variants[2], variant)
		if variants[3].get_item_metadata(variants[3].selected) != "fast":
			push_error("Expected Fast after switching from Sentinel to " + variants[2].get_item_text(variant))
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


func _rollback() -> bool:
	# Keep this runner alive across both real Start button transitions.
	var tree := get_tree()
	tree.current_scene = null
	Scenarios.select_scenario("default")
	var picker = preload("res://src/battle/scenario_picker.tscn").instantiate()
	tree.root.add_child(picker)
	tree.current_scene = picker
	var offline := picker.find_child("offline_opponent") as CheckButton
	if not offline.button_pressed:
		return false
	var variant := picker.find_child("offline_variant") as OptionButton
	var budget := picker.find_child("offline_budget") as OptionButton
	if not Scenarios.get_selected_scenario().offline_sentinel or budget.get_selected_id() != 5000:
		return false
	_select(variant, 0)
	if budget.disabled or budget.get_selected_id() != 500:
		return false
	picker.find_child("start_btn").pressed.emit()
	await tree.scene_changed
	var selected := Scenarios.get_selected_scenario()
	if not selected.offline_opponent or selected.offline_preview or selected.offline_sentinel or selected.budget_ms != 500:
		return false
	if tree.current_scene.units.offline_match == null:
		return false
	print("PASS rollback Default Offline AI Balanced Normal")
	for seat in ["terran", "zerg"]:
		if not await _launch_arena(seat, "vanguard_sentinel"):
			return false
	if not await _launch_arena("terran", "balanced"):
		return false
	print("PASS rollback Arena Handwritten Balanced")
	return true


func _launch_arena(seat: String, expected_profile: String) -> bool:
	var tree := get_tree()
	tree.change_scene_to_file("res://src/battle/arena_playtest_picker.tscn")
	await tree.scene_changed
	var picker := tree.current_scene
	var options := picker.find_children("*", "OptionButton", true, false)
	var profile: OptionButton = options[3]
	if options[2].selected != 0 or profile.get_item_metadata(profile.selected) != "vanguard_sentinel":
		return false
	if seat == "zerg":
		_select(options[1], 1)
	if expected_profile == "balanced":
		if not profile.is_visible_in_tree() or profile.disabled or profile.get_item_text(1) != "Balanced":
			return false
		_select(profile, 1)
	for button in picker.find_children("*", "Button", true, false):
		if button.text == "Start Arena Match":
			button.pressed.emit()
			await tree.scene_changed
			var config: Dictionary = Scenarios.get_selected_scenario().arena_playtest
			if config.ai_variant != "handwritten" or config.agent_profile != expected_profile or config.budget_ms != 0:
				return false
			var battle := tree.current_scene
			return battle.has_node("ArenaPlaytestController") and battle.units.offline_match == null \
				and battle.units.multiplayer_my_group == seat
	return false


func _tactical() -> bool:
	var weights := []
	weights.resize(19)
	weights.fill(0.0)
	var path := "user://fixture.json"
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(JSON.stringify({"format": "tactical_orders_v1", "epoch": 2, "rows": 1,
		"weights": weights, "source_id": "fixture", "datasets": {"fixture": {}},
		"ancestry": [], "parent": null, "plan_sha256": "a".repeat(64)}))
	file.close()
	var digest := FileAccess.get_sha256(path)
	var synthetic := "user://move.json"
	var model: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	model.erase("weights")
	model.format = "synthetic_move_v1"
	model.input_schema = "proposal_inputs_v1"
	model.move_bonus = 2
	file = FileAccess.open(synthetic, FileAccess.WRITE)
	file.store_string(JSON.stringify(model))
	file.close()
	var move_digest := FileAccess.get_sha256(synthetic)
	file = FileAccess.open("user://retained.json", FileAccess.WRITE)
	file.store_string(JSON.stringify([{"path": path, "sha256": digest},
		{"path": synthetic, "sha256": move_digest, "format": model.format, "input_schema": model.input_schema},
		{"path": path, "sha256": digest, "format": model.format},
		{"path": path, "sha256": digest, "input_schema": "future"},
		{"path": path, "sha256": "b".repeat(64)}, {"path": "user://missing", "sha256": digest}]))
	file.close()
	var tree := get_tree()
	tree.change_scene_to_file("res://src/battle/scenario_picker.tscn")
	await tree.scene_changed
	var link := tree.current_scene.find_child("Tactical", true, false) as Button
	if not link:
		return false
	link.pressed.emit()
	await tree.scene_changed
	var picker := tree.current_scene
	var options := picker.find_children("*", "OptionButton", true, false)
	var profile: OptionButton = options[2]
	var reports := picker.find_children("*", "FileDialog", true, false)
	if reports.is_empty():
		return false
	reports[0].file_selected.emit("user://retained.json")
	if options[0].item_count != 6 or profile.item_count != 3 or model.format not in profile.get_item_text(2) or not "Sentinel" in profile.text:
		return false
	_select(profile, 1)
	if not digest.left(12) in profile.text:
		return false
	for button in picker.find_children("*", "Button", true, false):
		if button.text == "Start Arena Match":
			button.pressed.emit()
			Scenarios.available_scenarios.back().arena_playtest.max_turns = 2
			await tree.scene_changed
			var config: Dictionary = Scenarios.get_selected_scenario().arena_playtest
			if config.initial_state != preload("res://tools/tactical_six.gd").opening(1) \
					or config.proposal_checkpoint.sha256 != digest or config.budget_ms != 5000:
				return false
			return await _play_tactical(tree.current_scene, config.initial_state, digest)
	return false


func _play_tactical(battle: Node, world: Dictionary, digest: String) -> bool:
	var units: UnitsContainer = battle.units
	if not units.offline_match:
		return false
	var turns := []
	units.offline_match.turn_resolved.connect(func(_turn, _state, actions, decision, _outcome):
		turns.append([actions.duplicate(true), decision.duplicate(true)])
	)
	for turn in [1, 2]:
		for step in range(10):
			var unit := units.current_unit
			if not unit:
				break
			EventBus.action_key_selected.emit(unit.def.get_move_action_keys_resolved().back())
		if turn == 2:
			var deadline := Time.get_ticks_msec() + 5500
			while not units.offline_match.planning_finished() and Time.get_ticks_msec() < deadline:
				await get_tree().process_frame
		EventBus.execute_turn_requested.emit()
		for frame in 400:
			await get_tree().process_frame
			if turns.size() == turn:
				break
		if turns.size() != turn:
			return false
		var choice: Dictionary = turns.back()[1]
		if turn == 1 and (not choice.early_submit or choice.actions.size() != 3):
			return false
		if turn == 2 and choice.diagnostics.get("learned_proposal", {}).get("sha256") != digest:
			return false
		if turn == 1 and battle.find_child("DecisionReview", true, false):
			return false
	var review := battle.find_child("DecisionReview", true, false) as RichTextLabel
	var selector := battle.find_child("ReviewTurn", true, false) as OptionButton
	if not review or not selector or selector.item_count != 2:
		return false
	_select(selector, 1)
	for phrase in [digest, "Alternative", "Predicted counter", "Your orders", "Outcome"]:
		if phrase not in review.text:
			return false
	for folder in DirAccess.get_directories_at("user://arena_playtests"):
		var trace = JSON.parse_string(FileAccess.get_file_as_string("user://arena_playtests/" + folder + "/trace.json"))
		if trace.source.map_profile == "tactical_six_v1":
			var restored: Dictionary = preload("res://src/battle/mistake_report.gd")._restore(trace)
			var replay := PureStateReplayV1.verify(PureStateReplayV1.build(world, restored.turns))
			if not _stale_rematch_blocked(battle):
				return false
			return replay.verified and trace.source.training_allowed == false and trace.source.evaluation_allowed == false \
				and trace.source.policy_identity.proposal_sha256 == digest \
				and trace.source.policy_identity.get("proposal_format") == "tactical_orders_v1" \
				and trace.source.policy_identity.get("proposal_input_schema") == "proposal_inputs_v1" \
				and trace.turns[0].ai_variant == "rest_fallback" and trace.turns[0].fallback == "rest" \
				and trace.turns[0].early_submit and trace.turns[1].ai_variant == "proposal" and trace.turns[1].ai_diagnostics.learned_proposal.sha256 == digest \
				and JSON.parse_string(JSON.stringify(replay.final_state)) == trace.final_state
	return false



func _stale_rematch_blocked(battle: Node) -> bool:
	var file := FileAccess.open("user://fixture.json", FileAccess.WRITE)
	file.store_string("{}")
	file.close()
	for button in battle.find_children("*", "Button", true, false):
		if button.text == "Rematch":
			button.pressed.emit()
			return button.disabled and battle.is_inside_tree()
	return false
