extends Button
## Only ordinary offline battles mount this control.

const Report = preload("res://src/battle/mistake_report.gd")

var note := LineEdit.new()
var save := Button.new()
var replay := Button.new()
var library := OptionButton.new()
var result := Label.new()
var paths := {}
var withheld := {}
var flagged := {}
var sight := {}
var visible_tiles := {}
var visible_units := {}
var human: String
var dialog := AcceptDialog.new()
var details := RichTextLabel.new()
var turns := OptionButton.new()
var back := Button.new()
var reports := []


func setup(offline: Node, units: UnitsContainer) -> void:
	human = units.multiplayer_my_group
	name = "MistakeReview"
	text = "Review AI"
	disabled = true
	offline.turn_resolved.connect(_resolved)
	EventBus.planning_started.connect(_remember_sight.bind(units))
	dialog.name = "Review"
	dialog.min_size = Vector2i(680, 480)
	dialog.title = "Review resolved turns"
	dialog.get_ok_button().text = "Close"
	add_child(dialog)
	var box := VBoxContainer.new()
	dialog.add_child(box)
	box.add_child(turns)
	back.name = "BackToTurn"
	back.hide()
	back.pressed.connect(func(): _show_turn(reports[turns.selected], true))
	box.add_child(back)
	details.size_flags_vertical = Control.SIZE_EXPAND_FILL
	details.selection_enabled = true
	box.add_child(details)
	note.name = "Note"
	note.placeholder_text = "Optional note · saved on this device"
	note.max_length = 500
	box.add_child(note)
	var buttons := HBoxContainer.new()
	box.add_child(buttons)
	save.name = "Save"
	save.text = "Save mistake"
	save.pressed.connect(_save)
	buttons.add_child(save)
	library.name = "Saved"
	library.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	library.fit_to_longest_item = false
	library.clip_text = true
	buttons.add_child(library)
	replay.name = "Replay"
	replay.text = "Replay saved decision"
	replay.pressed.connect(_replay)
	buttons.add_child(replay)
	result.name = "Result"
	result.max_lines_visible = 5
	result.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	box.add_child(result)
	details.text = "Resolve a turn to review this match, or replay a saved report below."
	turns.disabled = true
	save.disabled = true
	note.editable = false
	_refresh_library()
	disabled = library.item_count == 0
	turns.item_selected.connect(func(index): _show_turn(reports[index]))
	pressed.connect(func(): dialog.popup_centered_clamped(Vector2i(680, 480), 0.9))


# Test orders against sight at planning time. Using the board after
# movement would let a newly visible endpoint reveal a hidden origin.
func _remember_sight(units: UnitsContainer) -> void:
	sight.clear()
	var view := GameplayAI._player_view(units.match_session.state(), human)
	for group in view.groups:
		if group.name == human:
			for unit in group.units:
				var definition := load(unit.def_path) as UnitDefinition
				HexGrid.add_sight(sight, unit.cell[0], unit.cell[1], definition.sight_range)
	visible_tiles = view.tile_resources
	visible_units.clear()
	for side in view.groups:
		visible_units[side.name] = side.units


func _can_show(report: Dictionary) -> bool:
	for side in report.observation.groups:
		if not side.resources.is_empty():
			return false
		for unit in side.units:
			if unit not in visible_units.get(side.name, []):
				return false
	# A saved report includes sighting history. An older sighting can
	# disclose when a hidden observer lost sight of the player's units.
	for seen in report.observation.last_seen.values():
		if seen.turn != report.turn or seen.unit not in visible_units.get(human, []):
			return false
	for key in report.observation.tile_resources:
		if key not in visible_tiles or visible_tiles[key] != report.observation.tile_resources[key]:
			return false
	for order in report.orders[report.opponent]:
		for cell in order.path + [order.end_point]:
			if not HexGrid.is_visible_cell(sight, HexGrid.get_cell_key(cell[0], cell[1])):
				return false
	return true


func _resolved(turn: int, state: Dictionary, actions: Dictionary, decision: Dictionary, outcome: Dictionary) -> void:
	reports.append(Report.capture(turn, state, actions, decision, outcome, human))
	if not outcome.is_empty():
		withheld.clear()
		for row in reports:
			if row.turn in flagged:
				paths[row.turn] = Report.save(row)
				if not paths[row.turn].is_empty():
					flagged.erase(row.turn)
	elif not _can_show(reports.back()):
		withheld[turn] = true
	_refresh_library()
	turns.disabled = false
	turns.add_item("Turn %d" % turn)
	turns.select(reports.size() - 1)
	_show_turn(reports.back())
	disabled = false


func _show_turn(report: Dictionary, restore_draft := false) -> void:
	back.hide()
	turns.show()
	note.editable = true
	save.disabled = false
	note.show()
	if not restore_draft:
		note.text = report.note
	save.text = "Flag mistake" if report.turn in withheld else "Save mistake"
	if report.turn in withheld:
		details.text = "Fog of war · You can flag this turn now. Review and saving unlock at match end. Leaving early discards unsaved flags."
		result.text = "Flagged for saving when the match ends." if report.turn in flagged else ""
		return
	result.text = paths.get(report.turn, "")
	if report.turn in flagged:
		result.text = "Could not save. Please retry."
	if report.turn in paths:
		for i in library.item_count:
			if library.get_item_metadata(i) == paths[report.turn]:
				library.select(i)
	details.text = preload("res://src/battle/decision_inspector.gd").describe(report)
	details.scroll_to_line(0)


func _save() -> void:
	if save.disabled:
		return
	var report: Dictionary = reports[turns.selected]
	report.note = note.text
	if report.turn in withheld:
		flagged[report.turn] = true
		_show_turn(report)
		return
	var path := Report.save(report)
	if path.is_empty():
		result.text = "Could not save this report."
		return
	flagged.erase(report.turn)
	paths[report.turn] = path
	_refresh_library(path)
	result.text = ProjectSettings.globalize_path(path)


func _refresh_library(selected_path := "") -> void:
	library.clear()
	if DirAccess.dir_exists_absolute(Report.FOLDER):
		var names := DirAccess.get_files_at(Report.FOLDER)
		names.reverse()
		for entry in names:
			if entry.ends_with(".json"):
				var path := Report.FOLDER.path_join(entry)
				library.add_item(entry.get_basename())
				library.set_item_metadata(library.item_count - 1, path)
				if path == selected_path:
					library.select(library.item_count - 1)
	replay.disabled = library.item_count == 0
	library.disabled = replay.disabled


func _replay() -> void:
	save.disabled = true
	note.editable = false
	note.hide()
	turns.hide()
	if turns.selected >= 0:
		back.text = "Back to " + turns.get_item_text(turns.selected)
		back.show()
	var comparison := Report.replay(library.get_selected_metadata())
	result.text = comparison.get_slice("\n", 0)
	details.text = comparison
