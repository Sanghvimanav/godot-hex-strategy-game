extends PanelContainer
## Both live and replay summaries stay available until the next playback.

@onready var navigation: HBoxContainer = $margin/vbox/navigation
@onready var controls: HBoxContainer = $margin/vbox/controls
@onready var header: Button = $margin/vbox/title
@onready var scroll: ScrollContainer = $margin/vbox/scroll
@onready var lines_container: VBoxContainer = $margin/vbox/scroll/lines


func _ready() -> void:
	EventBus.playback_changed.connect(controls.set_visible)
	EventBus.playback_changed.connect(func(active: bool):
		if not active:
			navigation.hide())
	navigation.get_node("previous").pressed.connect(EventBus.replay_step_requested.emit.bind(-1))
	navigation.get_node("next").pressed.connect(EventBus.replay_step_requested.emit.bind(1))
	navigation.get_node("restart").pressed.connect(EventBus.replay_restart_requested.emit)
	EventBus.replay_navigation_changed.connect(func(can_previous: bool, can_next: bool):
		navigation.show()
		navigation.get_node("previous").disabled = not can_previous
		navigation.get_node("next").disabled = not can_next)
	controls.get_node("speed").pressed.connect(EventBus.cycle_playback_speed_requested.emit)
	controls.get_node("pause").pressed.connect(EventBus.toggle_replay_pause_requested.emit)
	EventBus.playback_controls_changed.connect(func(rate: float, replay: bool, paused: bool):
		controls.get_node("speed").text = "0.5×" if rate == 0.5 else "%d×" % rate
		controls.get_node("pause").visible = replay
		controls.get_node("pause").text = "Resume" if paused else "Pause")
	controls.get_node("skip").pressed.connect(EventBus.skip_playback_requested.emit)
	EventBus.show_replay_summary.connect(_on_show_replay_summary)
	EventBus.replay_history_changed.connect(func(turns: Array, _selected: int):
		if turns.is_empty():
			hide())
	scroll.get_v_scroll_bar().changed.connect(_follow_latest)
	header.toggled.connect(func(open: bool):
		scroll.visible = open
		reset_size())
	hide()


func _on_show_replay_summary(lines: Array, title: String) -> void:
	header.text = title
	for child in lines_container.get_children():
		lines_container.remove_child(child)
		child.queue_free()
	for line in lines:
		var label := Label.new()
		label.text = str(line)
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		if label.text.begins_with("▶ "):
			header.text = "%s   %s" % [title, label.text]
			label.add_theme_color_override("font_color", Color("ffd36a"))
		elif label.text.begins_with("  "):
			label.theme_type_variation = "UiHint"
		lines_container.add_child(label)
	show()
	_follow_latest()


func _follow_latest() -> void:
	if scroll.visible:
		scroll.scroll_vertical = int(scroll.get_v_scroll_bar().max_value)
