extends PanelContainer
## Both live and replay summaries stay available until the next playback.

@onready var header: Button = $margin/vbox/title
@onready var scroll: ScrollContainer = $margin/vbox/scroll
@onready var lines_container: VBoxContainer = $margin/vbox/scroll/lines


func _ready() -> void:
	EventBus.playback_changed.connect($margin/vbox/skip.set_visible)
	$margin/vbox/skip.pressed.connect(EventBus.skip_playback_requested.emit)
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
