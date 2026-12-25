extends Node


func _ready() -> void:
	call_deferred("_run")


func _fail(reason: String) -> void:
	push_error(reason)
	get_tree().quit(1)


func _run() -> void:
	var root := OS.get_environment("OFFLINE_TEST_ROOT")
	if root.is_empty() or not OS.get_user_data_dir().begins_with(root + "/"):
		return _fail("Run tests/run_mistake_review.sh in isolation")
	Scenarios.select_scenario("default")
	Scenarios.set_player_group("terran")
	Scenarios.offline_opponent = true
	Engine.time_scale = 12
	var battle = preload("res://src/battle/battle.tscn").instantiate()
	add_child(battle)
	await get_tree().process_frame
	var review := battle.find_child("MistakeReview", true, false) as Button
	if review == null or not review.disabled:
		return _fail("Expected review disabled before reveal")
	var ui = battle.get_node("turn_ui")
	for i in range(3):
		var unit = battle.units.current_unit
		EventBus.action_key_selected.emit(unit.def.get_move_action_keys_resolved().back())
	if not review.disabled or ui.execute_button.disabled:
		return _fail("Planning complete must not reveal orders")
	var deadline := Time.get_ticks_usec() + 500000
	while Time.get_ticks_usec() < deadline:
		await get_tree().process_frame
	ui.execute_button.pressed.emit()
	for frame in range(500):
		await get_tree().process_frame
		if not review.disabled:
			break
	if review.disabled or not get_viewport().get_visible_rect().encloses(review.get_global_rect()):
		return _fail("Review missing after resolution")
	review.pressed.emit()
	await get_tree().process_frame
	var modal := review.get_node("Review") as AcceptDialog

	if modal.size.y < 400 or not modal.visible or not Rect2i(get_viewport().get_visible_rect()).encloses(Rect2i(modal.position, modal.size)):
		return _fail("Review dialog clipped")
	if not get_viewport().get_visible_rect().encloses(ui.execute_button.get_global_rect()):
		return _fail("Execute clipped")
	var panel := modal.find_children("*", "RichTextLabel", true, false).front() as RichTextLabel
	var explanation := panel.get_parsed_text()
	for fact in ["Selected orders", "Your orders", "Actual outcome", "Match continues", "HP", "Predictions", "Worst reply", "Complete", "Average", "Alternative"]:
		if not explanation.contains(fact):
			return _fail("Missing decision evidence: " + fact + "\n" + explanation)
	var note := modal.find_child("Note", true, false) as LineEdit
	if note == null:
		return _fail("Expected an optional note")
	note.text = "Why this move?"
	modal.find_child("Save", true, false).pressed.emit()
	var folder := "user://mistakes"
	if not DirAccess.dir_exists_absolute(folder) or DirAccess.get_files_at(folder).size() != 1:
		return _fail("Expected one local report")
	var path := folder.path_join(DirAccess.get_files_at(folder)[0])
	var record: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(path))
	var saw_pruned := false
	for row in record.diagnostics.ranked_results:
		if row.average_complete:
			var full := "Complete   ·   %d/%d replies   ·   Worst %.2f   ·   Average %.2f" % [
				row.responses_considered, row.responses_total, row.worst_case_score, row.average_score]
			if not explanation.contains(full):
				return _fail("Missing complete evidence: " + full)
		if row.pruned:
			saw_pruned = true
			var evidence := "Pruned   ·   %d/%d replies   ·   Worst so far %.2f   ·   Average unavailable" % [
				row.responses_considered, row.responses_total, row.worst_case_score]
			if not explanation.contains(evidence):
				return _fail("Missing partial evidence: " + evidence)
	if not saw_pruned or not explanation.contains("Chosen") or not explanation.contains("not probabilities"):
		return _fail("Expected a chosen plan and a pruned alternative")
	print(explanation)
	if record.completed_stage != 2 or record.simulations <= 0:
		return _fail("Missing completed search")
	if record.note != note.text or record.observation.observer_group != "zerg" or record.turn != 1:
		return _fail("Lost note or position")
	if record.training_allowed or record.evaluation_allowed or record.orders.terran.size() != 3:
		return _fail("Diagnostic scope or orders lost")
	modal.find_child("Replay", true, false).pressed.emit()
	var result := modal.find_child("Result", true, false) as Label
	if not result.text.contains("Orders match"):
		return _fail(result.text)
	print(result.text)
	record.orders.zerg = []
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(JSON.stringify(record))
	file.close()
	modal.find_child("Replay", true, false).pressed.emit()
	if not result.text.contains("Orders differ"):
		return _fail("Replay did not detect changed orders")
	record.revision = "unavailable-build"
	file = FileAccess.open(path, FileAccess.WRITE)
	file.store_string(JSON.stringify(record))
	file.close()
	modal.find_child("Replay", true, false).pressed.emit()
	if not result.text.contains("unavailable-build"):
		return _fail("Missing compatibility warning")
	print(result.text)
	var offline = battle.get_node("OfflineMatch")
	var state := {"groups": record.observation.groups, "private": "secret"}
	var decision := {"settings": record.settings, "observation": record.observation,
		"actions": [{"unit_id": 4, "action_key": "fast_move", "path": [[-7, 0]], "end_point": [-7, 0]}]}
	offline.turn_resolved.emit(2, state, {}, decision, {})
	if not panel.get_parsed_text().contains("Fog of war") or panel.get_parsed_text().contains("Fast Move"):
		return _fail("Hidden order shown")
	note.text = "Hidden order"
	modal.find_child("Replay", true, false).pressed.emit()
	if note.editable or not modal.find_child("Save", true, false).disabled:
		return _fail("Saved replay allowed editing the live turn")
	var back := modal.find_child("BackToTurn", true, false) as Button
	if back == null or not back.visible:
		return _fail("Missing return to current turn")
	back.pressed.emit()
	if not note.editable or modal.find_child("Save", true, false).disabled or not panel.get_parsed_text().contains("Fog of war"):
		return _fail("Return did not restore current turn")
	if note.text != "Hidden order":
		return _fail("Replay lost the draft note")
	modal.find_child("Save", true, false).pressed.emit()
	if DirAccess.get_files_at(folder).size() != 1 or not result.text.contains("match ends"):
		return _fail("Hidden turn escaped before game over")
	offline.turn_resolved.emit(3, state, {}, decision, {"winner": "terran"})
	if not panel.get_parsed_text().contains("Terran won") or not panel.get_parsed_text().contains("No search evidence"):
		return _fail("Missing terminal outcome or unavailable evidence warning")
	var selector := modal.find_children("*", "OptionButton", true, false).front() as OptionButton
	selector.select(1)
	selector.item_selected.emit(1)
	if not panel.get_parsed_text().contains("(-7, 0)"):
		return _fail("Hidden turn still locked")
	if DirAccess.get_files_at(folder).size() != 2:
		return _fail("Flagged turn missing at game over")
	for entry in DirAccess.get_files_at(folder):
		var contents := FileAccess.get_file_as_string(folder.path_join(entry))
		if contents.contains("secret"):
			return _fail("Authoritative state leaked")
	decision.actions = []
	for option in PureStateLegalActions.get_legal_actions(decision.observation, 4):
		if option.action_key in UnitDefinition.REST_ACTION_KEYS:
			decision.actions.append(option)
			break
	decision.fallback = "rest"
	decision.completed_stage = 0
	offline.turn_resolved.emit(4, state, {}, decision, {"winner": "terran"})
	if not panel.get_parsed_text().contains("Rest fallback") or panel.get_parsed_text().contains("Worst reply"):
		return _fail("Fallback must not imply a scored decision")
	modal.find_child("Save", true, false).pressed.emit()
	modal.find_child("Replay", true, false).pressed.emit()
	if not result.text.contains("Orders match") or not result.text.contains("rest"):
		return _fail("Fallback replay reran search: " + result.text)
	print(result.text)
	battle.free()
	battle = preload("res://src/battle/battle.tscn").instantiate()
	add_child(battle)
	await get_tree().process_frame
	review = battle.find_child("MistakeReview", true, false)
	if review.disabled:
		return _fail("Saved reports inaccessible in new battle")
	review.pressed.emit()
	modal = review.get_node("Review")
	var library := modal.find_child("Saved", true, false) as OptionButton
	if library == null or library.item_count != 3:
		return _fail("Saved reports missing")
	panel = modal.find_children("*", "RichTextLabel", true, false).front()
	if panel.get_parsed_text().contains("Selected orders"):
		return _fail("New match leaked pending orders")
	library.select(0)
	modal.find_child("Replay", true, false).pressed.emit()
	if not modal.find_child("Result", true, false).text.contains("Orders match"):
		return _fail("Latest persisted report unavailable")
	offline = battle.get_node("OfflineMatch")
	var world: Dictionary = battle.units._build_game_state_from_scene()
	var turn := 0
	for field in ["public", "energy", "history", "inventory"]:
		turn += 1
		var view := GameplayAI.new().observe(world, "review", turn, "zerg")
		for side in view.groups:
			if side.name == "zerg":
				match field:
					"energy": side.units[0].energy = 999
					"history": view.last_seen[9] = {"turn": 0, "unit": {"unit_id": 9}}
					"inventory": side.resources = {"ore": 7}
		offline.turn_resolved.emit(turn, world, {}, {"settings": record.settings, "observation": view, "actions": []}, {})
		if field == "public":
			if not panel.get_parsed_text().contains("Actual outcome"):
				return _fail("Public resolution blocked")
		elif not panel.get_parsed_text().contains("Fog of war"):
			return _fail("Private " + field + " exposed before match end")
	print("PASS: review after reveal")
	get_tree().quit()
