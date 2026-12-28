extends Node
## Standalone scene smoke, using real picker, battle, planning UI and execution.

var _completed := 0
var _network_requested := false


func _ready() -> void:
	call_deferred("_run")


func _run() -> void:
	if FileAccess.file_exists(LlmAiSettings.USER_CONFIG_PATH):
		return _fail("Run tests/run_offline_match.sh to isolate your settings")
	var settings := LlmAiSettings.new()
	if "dummy" in OS.get_cmdline_user_args():
		var root := OS.get_environment("OFFLINE_TEST_ROOT")
		if root.is_empty() or not OS.get_user_data_dir().begins_with(root + "/"):
			return _fail("Expected an isolated settings directory")
		# A configured key exercises the bypass. An empty model also prevents
		# the HTTP client from dispatching a request if the bypass regresses.
		settings.api_key = "dummy"
		if settings.save_to_disk() != OK:
			return _fail("Cannot prepare dummy fixture")
	settings.load_from_disk()
	print("Testing offline play with key configured: ", settings.has_configured_key())
	Scenarios.select_scenario("default")
	var picker = preload("res://src/battle/scenario_picker.tscn").instantiate()
	add_child(picker)
	await get_tree().process_frame
	var toggle := picker.find_child("offline_opponent") as CheckButton
	if toggle == null or toggle.button_pressed or toggle.disabled:
		return _fail("Default must offer offline as opt-in")
	toggle.button_pressed = true
	if not Scenarios.get_selected_scenario().get("offline_opponent", false):
		return _fail("Local selection did not reach scenario")
	if not get_viewport().get_visible_rect().encloses(toggle.get_global_rect()):
		return _fail("Offline switch clipped")
	Scenarios.select_scenario("drill_scouts_vs_zergling")
	var drill := Scenarios.get_selected_scenario()
	if drill.has("offline_opponent") or drill.drill.scripted_groups != {"zerg": "advance_straight"}:
		return _fail("Local selection changed scripted drill")
	picker.free()
	EventBus.planning_complete.connect(func(): _completed += 1)
	EventBus.llm_planning_status.connect(func(status, _detail):
		if status != "idle":
			_network_requested = true
	)
	Engine.time_scale = 12
	if not _hidden_stack():
		return _fail("Unexpected panel for fogged stack")
	if not await _interrupt():
		return _fail("Worker interruption or stale result")
	if not await _play("zerg", false, true):
		return _fail("Immediate submission must commit a fallback once")
	for seat in ["terran", "zerg"]:
		if not await _play(seat):
			return _fail("Offline match failed for " + seat)
	if not await _play("zerg", true):
		return _fail("Live board mismatch must fall back atomically")
	print("PASS: both local matches finished")
	get_tree().quit()


func _fail(reason: String) -> void:
	push_error(reason)
	get_tree().quit(1)


func _play(seat: String, block_splash := false, instant := false) -> bool:
	Scenarios.select_scenario("default")
	Scenarios.set_player_group(seat)
	Scenarios.offline_opponent = true
	var battle = preload("res://src/battle/battle.tscn").instantiate()
	add_child(battle)
	var controller = battle.get_node_or_null("OfflineMatch")
	if controller == null:
		return false
	var units: UnitsContainer = battle.units
	var ui = battle.get_node("turn_ui")
	var resolutions := []
	controller.turn_resolved.connect(func(turn, _state, actions, decision, outcome):
		resolutions.append({"turn": turn, "actions": actions, "decision": decision, "outcome": outcome})
	)
	for turn in range(1, 21):
		var expected := {}
		var world := units._build_game_state_from_scene()
		world.hex_radius = battle.hex_map.hex_radius
		for unit in units.get_active_units():
			var uid: int = unit.get_meta("unit_id")
			if uid in expected or uid != ["Marine", "Scout", "Mage", "Zergling"].find(unit.def.name) + 1:
				return false
			var options := PureStateLegalActions.get_legal_actions(world, uid)
			if not options.is_empty():
				expected[uid] = {"group": str(unit.get_parent().name), "options": options}
		EventBus.planning_started.emit()
		EventBus.planning_complete.emit()
		if not ui.execute_button.disabled:
			push_error("Stale completion enabled Execute before orders")
			return false
		EventBus.llm_retry_requested.emit()
		_completed = 0
		for step in range(3):
			var unit = units.current_unit
			if unit == null:
				break
			if str(unit.get_parent().name) != seat:
				return false
			# Use the Mage's self-target burst whenever available. Other units rest.
			if unit.def.name == "Mage" and not unit.abilities_db.get_options_for_action_key("attack_area_adjacent").is_empty():
				EventBus.action_key_selected.emit("attack_area_adjacent")
			else:
				EventBus.action_key_selected.emit(unit.def.get_move_action_keys_resolved().back())
		if ui.execute_button.disabled or _completed != 1:
			return false
		EventBus.planning_complete.emit()
		EventBus.planning_started.emit()
		if ui.execute_button.disabled:
			push_error("Duplicate planning start blocked Execute")
			return false
		if turn == 2 and seat == "terran":
			ui.replay_button.pressed.emit()
			if not ui.execute_button.disabled:
				return false
			await EventBus.replay_finished
			if ui.execute_button.disabled:
				push_error("Replay did not restore Execute")
				return false
		# Emulate a board edge clipping the Mage's splash after pure planning.
		if block_splash:
			Navigation.grid[HexGrid.get_cell_key(-1, 0)].is_solid = true
		if not instant:
			# Wait through the Normal deadline with UI frames still running.
			var deadline := Time.get_ticks_usec() + 500000
			var frames := 0
			while Time.get_ticks_usec() < deadline:
				await get_tree().process_frame
				frames += 1
			if frames < 2:
				return false
		# A display correction just before Execute cannot become a gameplay change.
		var actor: Unit = units.get_active_units()[0]
		if turn <= 2:
			actor.health = 99
		ui.execute_button.pressed.emit()
		if units.get("match_session") == null or units.match_session.history().size() != turn:
			push_error("Execute must commit exactly once before playback")
			return false
		if turn <= 2:
			var committed: Dictionary = units.match_session.state()
			var found := TurnExecutionCore.find_unit_by_id(committed, actor.get_meta("unit_id"))
			if not found.is_empty() and found.unit.health > actor.max_health:
				push_error("Display health entered committed state")
				return false
		EventBus.execute_turn_requested.emit()
		for frame in range(400):
			await get_tree().process_frame
			if resolutions.size() >= turn:
				break
		if resolutions.size() != turn or _network_requested:
			return false
		var row: Dictionary = resolutions.back()
		if row.turn != turn or not row.decision.valid or row.decision.observation.observer_group == seat:
			return false
		for group in ["terran", "zerg"]:
			for action in row.actions[group]:
				var order: Dictionary = action.duplicate()
				if Actions.get_action_type(order.action_key) not in TurnExecutionCore.MOVE_TYPES:
					order.path = []
				var entry: Dictionary = expected.get(order.unit_id, {})
				if entry.get("group") != group or order not in entry.options:
					return false
				if group != seat and order not in row.decision.actions:
					return false
				expected.erase(order.unit_id)
		if not expected.is_empty():
			return false
		if instant:
			battle.free()
			return row.decision.get("fallback") == "rest" and row.decision.completed_stage == 0
		if block_splash:
			for order in row.decision.actions:
				if order.action_key not in UnitDefinition.REST_ACTION_KEYS:
					return false
			battle.free()
			return row.decision.get("fallback", "") == "live_options"
		if row.decision.completed_stage != 2 or row.decision.completed_usec > 500000:
			return false
		var replay := GameplayAI.choose_actions(row.decision.observation, row.decision.observation.observer_group, seat, row.decision.settings)
		if replay.actions != row.decision.actions:
			return false
		print("Offline ", seat, " turn ", turn, " verified ", row.outcome)
		if not row.outcome.is_empty():
			EventBus.planning_started.emit()
			EventBus.planning_complete.emit()
			EventBus.execute_turn_requested.emit()
			await get_tree().process_frame
			var passed: bool = (
				row.outcome.termination_reason == "elimination" and resolutions.size() == turn
				and not units.match_had_llm_validated_plan and not LlmPostGame.has_pending()
				and ui.execute_button.disabled and ui.turn_label.text == "Terran wins"
				and get_viewport().get_visible_rect().encloses(ui.turn_label.get_global_rect())
			)
			battle.free()
			return passed
	return false


func _hidden_stack() -> bool:
	Scenarios.select_scenario("default")
	Scenarios.set_player_group("zerg")
	Scenarios.offline_opponent = true
	var battle = preload("res://src/battle/battle.tscn").instantiate()
	add_child(battle)
	# Clicking a stack in the fog must look like clicking an empty hex.
	var units: UnitsContainer = battle.units
	var hidden := Vector2(-6, 0)
	for unit in units.get_active_units():
		if unit.get_parent().name == "terran":
			unit.global_position = Navigation.cell_to_world(hidden)
	battle.hex_map.refresh_fog()
	var panels := []
	EventBus.show_units_panel.connect(func(entries): panels.append(entries), CONNECT_ONE_SHOT)
	var click := InputEventMouseButton.new()
	click.button_index = MOUSE_BUTTON_LEFT
	click.pressed = true
	var viewport := get_viewport()
	var previous := viewport.canvas_transform
	click.position = viewport.get_mouse_position()
	viewport.canvas_transform = Transform2D(0, click.position - Navigation.cell_to_world(hidden))
	viewport.push_input(click, true)
	viewport.canvas_transform = previous
	battle.free()
	return panels == [[]]


func _interrupt() -> bool:
	Scenarios.select_scenario("default")
	Scenarios.set_player_group("zerg")
	Scenarios.offline_opponent = true
	var battle = preload("res://src/battle/battle.tscn").instantiate()
	add_child(battle)
	var world: Dictionary = battle.units._build_game_state_from_scene()
	world.hex_radius = battle.hex_map.hex_radius
	var definitions := []
	for side in world.groups:
		for unit in side.units:
			definitions.append(load(unit.def_path))
	# Exit with an outstanding request, then immediately plan another match.
	battle.free()
	var planner = preload("res://src/battle/ai/interruptible_planner.gd").new()
	var wide := GameplayAI.handwritten_settings(8, 32, 8, 32)
	wide.fixed_other_group_actions = {"zerg": [{"secret": true}]}
	world["submitted_actions"] = wide.fixed_other_group_actions
	var launch_time := Time.get_ticks_usec()
	planner.start(world, "local", 1, "terran", "zerg", wide, 5000)
	var setup_usec := Time.get_ticks_usec() - launch_time
	print("Planning start us ", setup_usec)
	if setup_usec >= 100000:
		return false
	var deadline := Time.get_ticks_usec() + 5000000
	while planner.completed_stage() == 0 and Time.get_ticks_usec() < deadline:
		await get_tree().process_frame
	var before := Time.get_ticks_usec()
	var result: Dictionary = planner.commit("local", 1)
	var latency := Time.get_ticks_usec() - before
	if not result.early_submit or result.completed_stage != 1 or latency > 50000:
		return false
	if not result.settings.fixed_other_group_actions.is_empty() or result.observation.has("submitted_actions"):
		return false
	if not planner.commit("local", 1).is_empty():
		return false
	planner.start(world, "local", 2, "zerg", "terran", wide, 0)
	# Let the interrupted job unwind before consuming the next mailbox.
	for frame in range(10):
		await get_tree().process_frame
	if not planner.commit("local", 1).is_empty() or not planner.commit("old", 2).is_empty():
		return false
	var next: Dictionary = planner.commit("local", 2)
	if next.completed_stage != 0 or next.early_submit or next.observation.observer_group != "zerg":
		return false
	var replay := GameplayAI.choose_actions(result.observation, "terran", "zerg", result.settings)
	print("Interrupt stage ", result.completed_stage, " commit us ", latency)
	return replay.actions == result.actions
