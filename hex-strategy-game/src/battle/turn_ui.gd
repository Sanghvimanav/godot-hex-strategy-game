extends CanvasLayer
const BattlePhase = preload("res://src/battle/battle_phase.gd")

@onready var turn_panel: PanelContainer = $turn_panel
@onready var execute_button: Button = $turn_panel/vbox/execute_button
@onready var replay_button: Button = $turn_panel/vbox/replay_button
@onready var replay_turn_picker: OptionButton = $turn_panel/vbox/replay_turn_picker
@onready var turn_label: Label = $turn_panel/vbox/turn_label
@onready var llm_status_label: Label = $turn_panel/vbox/llm_status_label
@onready var llm_retry_button: Button = $turn_panel/vbox/llm_retry_button
@onready var llm_thinking_button: Button = $turn_panel/vbox/llm_thinking_button
@onready var scenarios_button: Button = $turn_panel/vbox/scenarios_button
@onready var end_game_button: Button = $turn_panel/vbox/end_game_button
@onready var resources_panel: PanelContainer = $resources_panel
@onready var resources_label: Label = $resources_panel/margin/vbox/resources_label
@onready var hovered_tile_label: Label = $resources_panel/margin/vbox/hovered_tile_label
@onready var scenario_objective_label: Label = $scenario_objective_label

var _units_node: UnitsContainer
var _hex_map_node: Node
var _replay_turn_numbers: Array[int] = []
var _selected_replay_turn: int = 0
var _replay_available: bool = false
var _replay_in_progress: bool = false
var _updating_replay_picker: bool = false
var _resources_panel_base_height := 0.0
## Pixels between viewport bottom and turn panel bottom (kept fixed; panel grows upward).
var _turn_panel_bottom_margin := 12.0
var _llm_thinking_panel: PanelContainer

func _ready() -> void:
	execute_button.pressed.connect(_on_execute_pressed)
	execute_button.disabled = true
	if MultiplayerState.is_multiplayer:
		execute_button.text = "Submit"
	if scenarios_button:
		scenarios_button.pressed.connect(_on_scenarios_pressed)
		if MultiplayerState.is_multiplayer:
			scenarios_button.visible = false
	if end_game_button:
		end_game_button.pressed.connect(_on_end_game_pressed)
		end_game_button.visible = not MultiplayerState.is_multiplayer
	if llm_retry_button:
		llm_retry_button.pressed.connect(_on_llm_retry_pressed)
		llm_retry_button.visible = false
	_llm_thinking_panel = get_node_or_null("llm_thinking_panel")
	if llm_thinking_button:
		llm_thinking_button.pressed.connect(_on_llm_thinking_pressed)
	if replay_button:
		replay_button.pressed.connect(_on_replay_pressed)
	if replay_turn_picker:
		replay_turn_picker.item_selected.connect(_on_replay_turn_selected)
		replay_turn_picker.disabled = true
	EventBus.planning_started.connect(_on_planning_started)
	EventBus.planning_complete.connect(_on_planning_complete)
	EventBus.llm_planning_status.connect(_on_llm_planning_status)
	EventBus.turn_changed.connect(_on_turn_changed)
	EventBus.replay_available_changed.connect(_on_replay_available_changed)
	EventBus.replay_history_changed.connect(_on_replay_history_changed)
	EventBus.replay_finished.connect(_on_replay_finished)
	EventBus.tile_resource_changed.connect(_on_tile_resource_changed)
	_units_node = get_parent().get_node_or_null("units") as UnitsContainer
	if _units_node and MultiplayerState.is_multiplayer:
		_units_node.submission_changed.connect(_on_submission_changed)
	_hex_map_node = get_parent().get_node_or_null("hex_map")
	_resources_panel_base_height = resources_panel.offset_bottom - resources_panel.offset_top
	_update_turn_controls()
	_update_resource_inventory()
	_update_hovered_tile_resource()
	_fit_resources_panel_to_content()
	if turn_panel:
		get_viewport().size_changed.connect(_fit_turn_panel_to_content)
		if llm_status_label:
			llm_status_label.resized.connect(_fit_turn_panel_to_content)
		call_deferred("_fit_turn_panel_to_content")
	_apply_scenario_objective_banner()
	set_process(true)

func _apply_scenario_objective_banner() -> void:
	if scenario_objective_label == null:
		return
	var sc: Dictionary = Scenarios.get_selected_scenario()
	var txt: String = str(sc.get("description", "")).strip_edges()
	if sc.get("offline_sentinel", false):
		txt = ArenaPlaytestScenario.policy_label(ArenaPlaytestScenario.SENTINEL) + "\n" + txt
	scenario_objective_label.text = txt
	scenario_objective_label.visible = not txt.is_empty()

func _on_turn_changed(turn_number: int) -> void:
	if turn_label:
		turn_label.text = "Turn %d" % turn_number
	_update_resource_inventory()

func _on_llm_planning_status(status: String, detail: String) -> void:
	if llm_status_label == null:
		return
	var show_retry := status == "failed"
	if llm_retry_button:
		llm_retry_button.visible = show_retry
	if status.is_empty() or status == "idle":
		llm_status_label.text = ""
		call_deferred("_fit_turn_panel_to_content")
		return
	var line := status.capitalize()
	if not detail.is_empty():
		line = "%s: %s" % [line, detail]
	llm_status_label.text = line
	call_deferred("_fit_turn_panel_to_content")

func _fit_turn_panel_to_content() -> void:
	if turn_panel == null:
		return
	turn_panel.offset_bottom = -_turn_panel_bottom_margin
	var min_h: float = turn_panel.get_combined_minimum_size().y
	var h: float = maxf(min_h, turn_panel.size.y)
	h = maxf(h, 80.0)
	turn_panel.offset_top = turn_panel.offset_bottom - h

func _on_planning_started() -> void:
	execute_button.disabled = true
	if llm_status_label:
		llm_status_label.text = ""
	if llm_retry_button:
		llm_retry_button.visible = false
	call_deferred("_fit_turn_panel_to_content")
	if MultiplayerState.is_multiplayer:
		execute_button.text = "Submit"
	_update_turn_controls()
	_update_resource_inventory()

func _on_planning_complete() -> void:
	if _units_node and (_units_node.offline_match or MultiplayerState.is_multiplayer):
		_update_turn_controls()
		return
	execute_button.disabled = false

func _on_execute_pressed() -> void:
	EventBus.execute_turn_requested.emit()
	execute_button.disabled = true
	_update_turn_controls()

func _on_submission_changed(detail: String) -> void:
	match _units_node.battle_phase:
		BattlePhase.Phase.SUBMITTING:
			execute_button.text = "Submitting…"
		BattlePhase.Phase.WAITING:
			execute_button.text = "Waiting for opponents…"
		BattlePhase.Phase.PLANNING:
			execute_button.text = "Submit"
	llm_status_label.text = detail
	_update_turn_controls()

func _on_llm_retry_pressed() -> void:
	if llm_retry_button:
		llm_retry_button.visible = false
	EventBus.llm_retry_requested.emit()

func _on_llm_thinking_pressed() -> void:
	if _llm_thinking_panel and _llm_thinking_panel.has_method("toggle"):
		_llm_thinking_panel.toggle()

func _on_replay_pressed() -> void:
	var turn_to_replay: int = _selected_replay_turn
	if turn_to_replay <= 0 and not _replay_turn_numbers.is_empty():
		turn_to_replay = _replay_turn_numbers[_replay_turn_numbers.size() - 1]
	if not _units_node or not _units_node.can_replay_turn():
		_replay_in_progress = false
		_update_turn_controls()
		return
	EventBus.replay_turn_requested.emit(turn_to_replay)
	_replay_in_progress = true
	_update_turn_controls()

func _on_replay_finished() -> void:
	_replay_in_progress = false
	_update_turn_controls()

func _on_replay_available_changed(available: bool) -> void:
	_replay_available = available
	_update_turn_controls()

func _on_replay_history_changed(turn_numbers: Array, selected_turn: int) -> void:
	_replay_turn_numbers.clear()
	for raw_turn in turn_numbers:
		_replay_turn_numbers.append(int(raw_turn))
	var fallback_turn: int = _replay_turn_numbers[_replay_turn_numbers.size() - 1] if not _replay_turn_numbers.is_empty() else 0
	_selected_replay_turn = selected_turn if selected_turn > 0 else fallback_turn
	if replay_turn_picker:
		_updating_replay_picker = true
		replay_turn_picker.clear()
		for turn_number in _replay_turn_numbers:
			replay_turn_picker.add_item("Turn %d" % turn_number)
		var selected_index: int = _replay_turn_numbers.find(_selected_replay_turn)
		if selected_index < 0 and not _replay_turn_numbers.is_empty():
			selected_index = _replay_turn_numbers.size() - 1
			_selected_replay_turn = _replay_turn_numbers[selected_index]
		if selected_index >= 0:
			replay_turn_picker.select(selected_index)
		_updating_replay_picker = false
	_update_turn_controls()

func _on_replay_turn_selected(index: int) -> void:
	if _updating_replay_picker:
		return
	if index < 0 or index >= _replay_turn_numbers.size():
		return
	_selected_replay_turn = _replay_turn_numbers[index]
	_update_turn_controls()

func _update_turn_controls() -> void:
	var has_history: bool = not _replay_turn_numbers.is_empty()
	var can_replay := _units_node != null and _units_node.can_replay_turn()
	if _units_node and (_units_node.offline_match or MultiplayerState.is_multiplayer):
		execute_button.disabled = not _units_node.can_execute_turn()
	if MultiplayerState.is_multiplayer and MultiplayerState.is_host and _units_node:
		end_game_button.text = "Restart match"
		end_game_button.visible = _units_node.replay_terminal and can_replay
	if replay_button:
		replay_button.disabled = (not _replay_available) or (not has_history) or _replay_in_progress or not can_replay
	if replay_turn_picker:
		replay_turn_picker.disabled = (not has_history) or _replay_in_progress or not can_replay

func _on_tile_resource_changed(_q: int, _r: int, _resource_type: String, _amount: int, _max_amount: int, _reason: String) -> void:
	_update_hovered_tile_resource()

func _on_scenarios_pressed() -> void:
	get_tree().change_scene_to_file("res://src/battle/scenario_picker.tscn")


func _on_end_game_pressed() -> void:
	if MultiplayerState.is_multiplayer:
		if MultiplayerState.is_host and _units_node.replay_terminal and _units_node.can_replay_turn():
			var state := MultiplayerState.pending_battle_state
			GameServer.receive_host_packet({type = "restart", game_id = state.game_id, instance_id = state.instance_id})
		return
	if _units_node.offline_match == null:
		LlmPostGame.capture_from_battle(_units_node)
	get_tree().change_scene_to_file("res://src/battle/scenario_picker.tscn")

func _process(_delta: float) -> void:
	_update_hovered_tile_resource()

func _update_resource_inventory() -> void:
	if resources_label == null:
		return
	var inventory: Dictionary = _get_player_resource_inventory()
	var next_text := "None"
	if inventory.is_empty():
		if resources_label.text != next_text:
			resources_label.text = next_text
			_fit_resources_panel_to_content()
		return
	var keys: Array = inventory.keys()
	keys.sort()
	var lines: Array[String] = []
	for key in keys:
		lines.append("%s: %d" % [str(key).capitalize(), int(inventory.get(key, 0))])
	next_text = "\n".join(lines)
	if resources_label.text != next_text:
		resources_label.text = next_text
		_fit_resources_panel_to_content()

func _get_player_resource_inventory() -> Dictionary:
	if _units_node == null:
		return {}
	var group_name := _units_node.multiplayer_my_group
	if group_name.is_empty():
		if _units_node.groups.is_empty():
			return {}
		group_name = str(_units_node.groups[0].name)
	for g in _units_node.groups:
		if str(g.name) != group_name:
			continue
		if g.has_meta("resource_inventory"):
			var data = g.get_meta("resource_inventory")
			if data is Dictionary:
				return data.duplicate(true)
		return {}
	return {}

func _update_hovered_tile_resource() -> void:
	if hovered_tile_label == null:
		return
	var next_text := "Hover: n/a"
	if _hex_map_node == null or not _hex_map_node.has_method("get_resource_info_at_cell"):
		if hovered_tile_label.text != next_text:
			hovered_tile_label.text = next_text
			_fit_resources_panel_to_content()
		return
	var scene = get_tree().current_scene
	if not (scene is Node2D):
		if hovered_tile_label.text != next_text:
			hovered_tile_label.text = next_text
			_fit_resources_panel_to_content()
		return
	var mouse_world: Vector2 = scene.get_global_mouse_position()
	var cell: Vector2 = Navigation.world_to_cell(mouse_world)
	var cell_i := Vector2i(int(cell.x), int(cell.y))
	if not Navigation.is_valid_cell(cell):
		next_text = "Hover: out of map"
		if hovered_tile_label.text != next_text:
			hovered_tile_label.text = next_text
			_fit_resources_panel_to_content()
		return
	var info: Dictionary = _hex_map_node.get_resource_info_at_cell(cell_i)
	var lines: Array[String] = [_build_hovered_resource_line(cell_i, info)]
	var units_at_cell: Array = _get_visible_units_at_hovered_cell(cell_i)
	if units_at_cell.is_empty():
		lines.append("Units: none")
	else:
		lines.append("Units (%d):" % units_at_cell.size())
		for unit in units_at_cell:
			lines.append("- %s" % _format_hovered_unit_line(unit))
	next_text = "\n".join(lines)
	if hovered_tile_label.text != next_text:
		hovered_tile_label.text = next_text
		_fit_resources_panel_to_content()

func _build_hovered_resource_line(cell_i: Vector2i, info: Dictionary) -> String:
	if info.is_empty():
		return "Hover [%d,%d]: no resource" % [cell_i.x, cell_i.y]
	var rtype: String = str(info.get("resource_type", "resource"))
	var amount: int = int(info.get("amount", 0))
	var max_amount: int = int(info.get("max_amount", 0))
	if rtype == "people":
		return "Hover [%d,%d]: village people %d/%d" % [cell_i.x, cell_i.y, amount, max_amount]
	if rtype == "crystal":
		return "Hover [%d,%d]: crystal %d/%d" % [cell_i.x, cell_i.y, amount, max_amount]
	return "Hover [%d,%d]: %s %d/%d" % [cell_i.x, cell_i.y, rtype, amount, max_amount]

func _get_visible_units_at_hovered_cell(cell_i: Vector2i) -> Array:
	var result: Array = []
	if _units_node == null:
		return result
	var all_units: Array[Unit] = _units_node.get_all_units()
	for unit in all_units:
		if not is_instance_valid(unit) or not unit.is_active or not unit.visible:
			continue
		var unit_cell := unit.cell
		if int(unit_cell.x) == cell_i.x and int(unit_cell.y) == cell_i.y:
			result.append(unit)
	return result

func _format_hovered_unit_line(unit: Unit) -> String:
	var unit_name: String = unit.def.name if unit.def else "Unit"
	var group_name: String = unit.get_parent().name if unit.get_parent() else "?"
	var energy_now: int = unit.energy if unit.max_energy > 0 else 0
	var energy_max: int = unit.max_energy if unit.max_energy > 0 else 0
	return "[%s] %s HP %d/%d E %d/%d" % [group_name, unit_name, unit.health, unit.max_health, energy_now, energy_max]

func _fit_resources_panel_to_content() -> void:
	if resources_panel == null:
		return
	var min_height := resources_panel.get_combined_minimum_size().y
	var desired_height: float = max(_resources_panel_base_height, min_height)
	var current_height := resources_panel.offset_bottom - resources_panel.offset_top
	if is_equal_approx(current_height, desired_height):
		return
	# Keep bottom edge fixed and grow upward when content needs more height.
	resources_panel.offset_top = resources_panel.offset_bottom - desired_height

func show_offline_result(outcome: Dictionary) -> void:
	execute_button.disabled = true
	turn_label.text = "Draw" if outcome.winner == "" else "%s wins" % str(outcome.winner).capitalize()
	if outcome.termination_reason == "invalid_plan":
		turn_label.text = "Planning failed"
	elif outcome.termination_reason == "resolution_failed":
		turn_label.text = "Turn resolution failed"
