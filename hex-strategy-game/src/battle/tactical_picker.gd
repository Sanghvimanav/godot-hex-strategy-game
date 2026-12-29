extends Control

const Arena = preload("res://src/battle/arena_playtest_scenario.gd")
const CATALOG := "user://proposal_checkpoints.json"

var formation := OptionButton.new()
var side := OptionButton.new()
var opponent := OptionButton.new()
var detail := Label.new()
var dialog := FileDialog.new()


static func add_link(parent: Control) -> void:
	var button := Button.new()
	button.name = "Tactical"
	button.text = "Tactical 3v3"
	button.tooltip_text = "Play Sentinel or load a retained proposal checkpoint"
	parent.add_child(button)
	button.pressed.connect(func(): button.get_tree().change_scene_to_file("res://src/battle/tactical_picker.tscn"))


func _ready() -> void:
	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(center)
	var panel := PanelContainer.new()
	panel.theme_type_variation = &"UiMainCard"
	center.add_child(panel)
	var box := VBoxContainer.new()
	box.custom_minimum_size.x = 560
	box.add_theme_constant_override("separation", 14)
	panel.add_child(box)
	var title := Label.new()
	title.text = "Tactical 3v3"
	title.theme_type_variation = &"UiTitle"
	box.add_child(title)
	for family in Arena.Tactical.FAMILIES:
		formation.add_item(family.capitalize())
	side.add_item("Terran")
	side.add_item("Zerg")
	opponent.add_item("Sentinel")
	opponent.set_item_metadata(0, {})
	for entry in [["Formation", formation], ["Your faction", side], ["Opponent", opponent]]:
		var row := HBoxContainer.new()
		box.add_child(row)
		var label := Label.new()
		label.text = entry[0]
		label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(label)
		row.add_child(entry[1])
	var rules := Label.new()
	rules.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	rules.text = "Eliminate all enemies or hold their Command hex through a full turn. Up to 60 turns. Expert AI thinks for up to 5 seconds. Submit early to stop it. Private diagnostics only."
	box.add_child(rules)
	detail.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	detail.custom_minimum_size.y = 60
	box.add_child(detail)
	detail.text = "Load a trusted retention report to add local checkpoints."
	dialog.access = FileDialog.ACCESS_FILESYSTEM
	dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	dialog.title = "Open trusted retention report"
	dialog.add_filter("*.json", "Retention report")
	dialog.show_hidden_files = true
	add_child(dialog)
	dialog.file_selected.connect(_load_report)
	var buttons := HBoxContainer.new()
	box.add_child(buttons)
	for entry in [["Back", func(): get_tree().change_scene_to_file("res://src/main_menu.tscn")],
			["Load report…", func(): dialog.popup_centered_ratio(0.8)], ["Start Arena Match", _start]]:
		var button := Button.new()
		button.text = entry[0]
		button.pressed.connect(entry[1])
		button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		buttons.add_child(button)
	if FileAccess.file_exists(CATALOG):
		_load_report(CATALOG)


func _load_report(path: String) -> void:
	var report := FileAccess.open(path, FileAccess.READ)
	var rows = JSON.parse_string(report.get_as_text()) if report and report.get_length() <= 1048576 else null
	var count := 0
	if rows is Array:
		for row in rows:
			if not row is Dictionary:
				continue
			var model := Arena.Proposal.load_checkpoint(row)
			if model.is_empty():
				continue
			var label := "Epoch %d · %s" % [model.epoch, row.sha256.left(12)]
			if model.format != Arena.Proposal.LINEAR:
				label += " · " + model.format
			opponent.add_item(label)
			opponent.set_item_metadata(opponent.item_count - 1, {"path": row.path, "sha256": row.sha256,
				"format": model.format, "input_schema": model.input_schema})
			count += 1
	detail.text = "Added %d verified checkpoints. Choose an opponent above." % count if count else "No compatible checkpoints found. Check report paths and digests."


func _start() -> void:
	var group := side.text.to_lower()
	var scenario := Arena.tactical(formation.selected + 1, group, opponent.get_item_metadata(opponent.selected))
	if scenario.is_empty():
		detail.text = "Cannot start. Check the selected file and its digest."
		return
	preload("res://src/battle/arena_playtest_picker.gd").launch(get_tree(), scenario, group)
