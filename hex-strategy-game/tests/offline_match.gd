extends Node
## Standalone scene smoke, using real picker, battle, planning UI and execution.

var _completed := 0
var _network_requested := false


func _ready() -> void:
	call_deferred("_run")


func _run() -> void:
	if FileAccess.file_exists(LlmAiSettings.USER_CONFIG_PATH):
		return _fail("Run tests/run_offline_match.sh to isolate your settings")
	if not _review_changed_winner():
		return _fail("Review must distinguish the root winner from the final choice")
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
	if toggle == null or not toggle.button_pressed or toggle.disabled:
		return _fail("Default must enable Offline AI")
	if not Scenarios.get_selected_scenario().get("offline_opponent", false):
		return _fail("Local selection did not reach scenario")
	if not get_viewport().get_visible_rect().encloses(toggle.get_global_rect()):
		return _fail("Offline switch clipped")
	var variant := picker.find_child("offline_variant") as OptionButton
	var budget := picker.find_child("offline_budget") as OptionButton
	if variant.item_count != 3 or variant.get_item_text(variant.selected) != "Sentinel" or not Scenarios.get_selected_scenario().offline_sentinel:
		return _fail("Expected Sentinel on fresh launch")
	if not budget.disabled or budget.get_selected_id() != 5000 or Scenarios.get_selected_scenario().budget_ms != 5000:
		return _fail("Sentinel must lock Expert")
	variant.select(0)
	variant.item_selected.emit(0)
	var restored := Scenarios.get_selected_scenario()
	if not restored.offline_opponent or restored.offline_sentinel or restored.offline_preview \
			or budget.disabled or budget.get_selected_id() != 500 or restored.budget_ms != 500:
		return _fail("Leaving Sentinel must restore Balanced Normal")
	toggle.button_pressed = false
	for button in picker.main_list.get_children():
		if button.button_pressed:
			button.pressed.emit()
	if toggle.button_pressed or Scenarios.get_selected_scenario().has("offline_opponent"):
		return _fail("Reselecting Default must preserve disabled Offline AI")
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
	for seat in ["terran", "zerg"]:
		if not await _play(seat, false, false, true):
			return _fail("Sentinel parity failed for " + seat)
	if not await _play("zerg", false, true, true):
		return _fail("Immediate Sentinel submission must commit one legal stage")
	if not await _play("zerg", false, true):
		return _fail("Immediate submission must commit one legal stage")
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


func _play(seat: String, block_splash := false, instant := false, sentinel := false) -> bool:
	Scenarios.select_scenario("default")
	var reference := GameplayAI.new()
	var tree := get_tree()
	tree.current_scene = null
	var picker = preload("res://src/battle/scenario_picker.tscn").instantiate()
	tree.root.add_child(picker)
	tree.current_scene = picker
	var faction: OptionButton = picker.team_selection_option
	for index in faction.item_count:
		if faction.get_item_text(index) == seat.capitalize():
			faction.select(index)
			faction.item_selected.emit(index)
	if not sentinel:
		picker.offline_variant.select(0)
		picker.offline_variant.item_selected.emit(0)
	picker.start_btn.pressed.emit()
	await tree.scene_changed
	var battle = tree.current_scene
	if battle.units.multiplayer_my_group != seat:
		return false
	var controller = battle.get_node_or_null("OfflineMatch")
	if controller == null:
		return false
	var units: UnitsContainer = battle.units
	var ui = battle.get_node("turn_ui")
	var identity := "Vanguard Sentinel · e309000 · 5000 ms"
	if ui.scenario_objective_label.text.contains(identity) != sentinel:
		push_error("Unexpected launch identity")
		return false
	var resolutions := []
	controller.turn_resolved.connect(func(turn, _state, actions, decision, outcome):
		resolutions.append({"turn": turn, "actions": actions, "decision": decision, "outcome": outcome})
	)
	for turn in range(1, 21):
		var expected := {}
		var world := units.match_session.state()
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
		var frozen := {}
		if sentinel and not instant:
			while not controller.planning_finished():
				await get_tree().process_frame
			var ai := "terran" if seat == "zerg" else "zerg"
			frozen = reference.plan_turn(world, "reference", turn, ai, seat,
					ArenaPlaytestScenario.search_settings("vanguard_sentinel", "handwritten"))
		elif not instant:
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
			var stage: int = row.decision.completed_stage
			var expected_fallback := "rest" if stage == 0 else ""
			return row.decision.early_submit and stage in [0, 1, 2] and row.decision.fallback == expected_fallback
		if sentinel:
			var decision: Dictionary = row.decision
			if decision.budget_ms != 5000 or decision.completed_usec > 5000000 or decision.completed_stage != 2 \
					or decision.settings != frozen.settings or decision.actions != frozen.actions \
					or decision.observation != frozen.observation or not decision.diagnostics.has("depth"):
				return false
			var resolved := PureStateSimulator.simulate_turn(world, row.actions)
			PureStateGameRollout.deliver_feedback(reference, frozen, resolved)
			const Report = preload("res://src/battle/mistake_report.gd")
			var report := Report.capture(turn, resolved.next_state, row.actions, decision, row.outcome, seat)
			var path := Report.save(report)
			var saved: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
			var pin: Dictionary = saved.get("policy_identity", {})
			if pin.get("agent_profile") != "vanguard_sentinel" or pin.get("policy_revision") != "e3090005f6d838e31d9dbb7f00b474f67f7323a9" \
					or pin.get("deadline_ms") != 5000 or pin.get("refinement_ms") != 4500 or pin.get("root_simulations") != 16 \
					or saved.get("delivery") != "offline_expert" or saved.opponent == seat or saved.scenario != "default":
				push_error("Saved identity disagrees with launch")
				return false
			var replayed := Report.replay(path)
			if not _reject_damaged_replays(path):
				return false
			if not replayed.begins_with("Orders match") or not replayed.contains("Vanguard"):
				push_error("Saved decision did not replay Vanguard refinement")
				return false
			if turn == 2 or not row.outcome.is_empty():
				ui.show_offline_result({"winner": seat, "termination_reason": "elimination"})
				if not ui.scenario_objective_label.visible or not ui.scenario_objective_label.text.contains(identity):
					return false
				battle.free()
				return true
			continue
		if block_splash:
			for order in row.decision.actions:
				if order.action_key not in UnitDefinition.REST_ACTION_KEYS:
					return false
			battle.free()
			return row.decision.get("fallback", "") == "live_options"
		if row.decision.settings != GameplayAI.resolve_settings(PureStateArenaSuite.agent_settings("balanced")):
			return false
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
	var world: Dictionary = battle.units.match_session.state()
	var definitions := []
	for side in world.groups:
		for unit in side.units:
			definitions.append(load(unit.def_path))
	# Exit with an outstanding request, then immediately plan another match.
	battle.free()
	var planner = preload("res://src/battle/ai/interruptible_planner.gd").new()
	var sentinel := ArenaPlaytestScenario.search_settings("vanguard_sentinel", "handwritten")
	planner.start(world, "deadline", 1, "terran", "zerg", sentinel, 0)
	var expired: Dictionary = planner.commit("deadline", 1)
	if expired.completed_stage != 0 or expired.fallback != "rest" or expired.early_submit or not expired.observation.has("tracks"):
		push_error("Expired Sentinel must carry fair observation into the next turn")
		return false
	for submit in [false, true]:
		var search := InterruptedSearch.new()
		search.view = expired.observation
		search.settings = expired.settings
		search.ai = "terran"
		search.human = "zerg"
		search.started = Time.get_ticks_usec()
		search.deadline = search.started + 5000000
		search.submit = submit
		search.run()
		var retained := search.stop()
		if not search.late_result or retained.completed_stage != 1 or retained != search.snapshot:
			push_error("Interrupted refinement replaced or mutated the published root")
			return false
	planner.start(world, "sentinel", 1, "terran", "zerg", sentinel, 6000)
	while planner.completed_stage() < 2 and not planner.is_finished():
		await get_tree().process_frame
	var frozen: Dictionary = planner.commit("sentinel", 1)
	if frozen.budget_ms != 5000 or frozen.completed_usec > 5000000 or not frozen.diagnostics.has("depth"):
		return false
	var reference := GameplayAI.new().plan_turn(world, "reference", 1, "terran", "zerg", sentinel)
	if frozen.actions != reference.actions or frozen.settings != reference.settings:
		return false
	var absent := world.duplicate(true)
	for group in absent.groups:
		if group.name == "zerg":
			group.units.clear()
	if planner.deliver_feedback(frozen, {"recording": {"died_ids": [1, 4]}}) != [4]:
		return false
	planner.start(absent, "sentinel", 2, "terran", "zerg", sentinel, 0)
	if not planner.commit("sentinel", 2).observation.last_seen.is_empty():
		return false
	planner.start(world, "old", 1, "terran", "zerg", sentinel, 0)
	planner.commit("old", 1)
	planner.start(absent, "old", 2, "terran", "zerg", sentinel, 0)
	var hidden: Dictionary = planner.commit("old", 2)
	if not hidden.observation.last_seen.has(4) or not planner.deliver_feedback(hidden, {"recording": {"died_ids": [4]}}).is_empty():
		return false
	planner.start(absent, "new", 1, "terran", "zerg", sentinel, 0)
	if not planner.commit("new", 1).observation.last_seen.is_empty():
		return false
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


func _review_changed_winner() -> bool:
	const Inspector = preload("res://src/battle/decision_inspector.gd")
	var root := [{"unit_id": 1, "action_key": "move", "end_point": [1, 2]}]
	var chosen := [{"unit_id": 1, "action_key": "move", "end_point": [2, 1]}]
	var review := Inspector.describe({
		"human": "terran", "opponent": "zerg", "completed_stage": 2, "simulations": 8,
		"orders": {"terran": [], "zerg": chosen}, "outcome": {}, "after": {"groups": []},
		"fallback": "", "diagnostics": {
			"depth": {"changed": true}, "base_actions": root,
			"ranked_results": [{"actions": root}, {"actions": chosen}],
		},
	})
	return review.contains("Root scores") and review.contains("Refinement changed the winner") \
		and review.contains("Root winner   ·   #1 Move → (1, 2)") and review.contains("Chosen   ·   #1 Move → (2, 1)")


func _reject_damaged_replays(path: String) -> bool:
	const Report = preload("res://src/battle/mistake_report.gd")
	var saved: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	var damaged := path + ".broken"
	for field in ["diagnostics", "depth", "poll", "tracks", "cell", "policy", "revision", "feature",
			"stage", "budget", "completed", "root", "work", "seat", "delivery", "refinement", "scenario"]:
		var copy := saved.duplicate(true)
		match field:
			"policy": copy.erase("policy_identity")
			"revision": copy.policy_identity.policy_revision = "stale"
			"feature": copy.settings.hidden_home = false
			"stage": copy.completed_stage = 1
			"budget": copy.budget_ms = 6000
			"completed": copy.completed_usec = 5000001
			"root": copy.diagnostics.base_simulations = 17
			"work": copy.diagnostics.depth.total_simulations += 1
			"seat": copy.human = copy.opponent
			"delivery": copy.delivery = "arena"
			"refinement": copy.policy_identity.refinement_ms = 5000
			"scenario": copy.scenario = "arena"
			"diagnostics": copy.erase("diagnostics")
			"depth": copy.diagnostics.depth = []
			"poll": copy.diagnostics.depth.deadline_poll = "0"
			"tracks": copy.observation.tracks = []
			"cell":
				copy.observation.tracks = {"4": {"age": 1, "unit": {"def_path": Report.DEFAULT_UNITS[0]}, "cells": [[1]]}}
		var file := FileAccess.open(damaged, FileAccess.WRITE)
		file.store_string(JSON.stringify(copy))
		file.close()
		if not Report.replay(damaged).begins_with("Invalid "):
			push_error("Damaged report accepted: " + field)
			return false
	return true


# Drive the real worker synchronously. At the first refinement poll either
# commit early or advance the deadline, then let the late worker finish.
class InterruptedSearch extends "res://src/battle/ai/interruptible_planner.gd".Search:
	var snapshot := {}
	var submit := false
	var late_result := false

	func publish(result: Dictionary, stage: int) -> void:
		super.publish(result, stage)
		if stage == 1:
			snapshot = result.duplicate(true)
		else:
			late_result = true

	func expired() -> bool:
		if not snapshot.is_empty():
			if submit:
				stop()
			else:
				deadline = started - 1
		return super.expired()
