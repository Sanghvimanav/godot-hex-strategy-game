extends Node2D

@onready var hex_map: Node2D = %hex_map
@onready var units: UnitsContainer = %units
@onready var camera: Camera2D = $Camera2D

const ArenaPlaytestController = preload("res://src/battle/arena_playtest_controller.gd")
const SCROLL_SPEED := 200.0
const ZOOM_MIN := 1.5
const ZOOM_MAX := 4.0
const ZOOM_STEP := 0.1

var _panning := false
var _updates: Array[Dictionary] = []
var _presenting := false
var _queued_readiness := {}
var _expected_turn: int
var _closed := false
var _syncing := false
var _generation := 0
var _disconnected := false
var _arena_playtest_controller: ArenaPlaytestController

func _ready() -> void:
	# Navigation is initialized by hex_map._ready() (runs before units)
	if MultiplayerState.is_multiplayer and not MultiplayerState.pending_battle_state.is_empty():
		_expected_turn = MultiplayerState.pending_battle_state.turn
		units.apply_multiplayer_state(MultiplayerState.pending_battle_state)
		units.multiplayer_my_group = MultiplayerState.my_group
		units.start_battle()
		var gs: Node = get_node_or_null("/root/GameServer")
		if gs != null and gs.has_signal("host_message_received"):
			if MultiplayerState.is_host:
				gs.host_message_received.connect(_on_game_server_message)
			elif gs.has_signal("server_message_received"):
				gs.server_message_received.connect(_on_game_server_message)
				multiplayer.server_disconnected.connect(_disconnect_match)
	else:
		var scenario := Scenarios.get_selected_scenario()
		if not scenario.is_empty():
			var arena_config_variant = scenario.get("arena_playtest", {})
			var arena_enabled := arena_config_variant is Dictionary and bool((arena_config_variant as Dictionary).get("enabled", false))
			units.apply_scenario(scenario)
			if arena_enabled:
				_arena_playtest_controller = ArenaPlaytestController.new()
				_arena_playtest_controller.name = "ArenaPlaytestController"
				add_child(_arena_playtest_controller)
				if not _arena_playtest_controller.setup(scenario, units, hex_map):
					push_error("Failed to initialize Arena playtest controller")
		units.multiplayer_my_group = Scenarios.get_human_group_name_for_local_battle()
		if scenario.get("offline_opponent", false):
			var offline := preload("res://src/battle/offline_match.gd").new()
			offline.name = "OfflineMatch"
			add_child(offline)
			units.offline_match = offline
			var settings := preload("res://src/battle/ai/local_opponent.gd").settings(scenario.offline_preview)
			offline.setup(units, settings, scenario.budget_ms)
			var review := preload("res://src/battle/mistake_review.gd").new()
			$turn_ui/turn_panel/vbox.add_child(review)
			review.setup(offline, units)
		if units.offline_match != null:
			$turn_ui.llm_thinking_button.hide()
			$turn_ui.end_game_button.hide()
		units.start_battle()

func _on_game_server_message(obj: Dictionary) -> void:
	if _disconnected:
		return
	var kind: String = obj.get("type", "")
	var state: Dictionary = obj.get("state", {})
	var result: Dictionary = obj.get("turn_result", {})
	var current := MultiplayerState.pending_battle_state
	if kind == "interrupted" and obj.get("game_id") == current.game_id and obj.get("instance_id") == current.instance_id:
		_disconnect_match()
		return
	if kind == "game_state" and obj.get("previous_instance_id") == current.instance_id \
			and state.get("game_id") == current.game_id and state.get("instance_id") != current.instance_id:
		_syncing = true
		_interrupt("Restarting match…")
		MultiplayerState.pending_battle_state = state
		_restore(state, true)
		return
	if kind in ["submission_accepted", "submission_rejected", "readiness"]:
		if _closed or _syncing or obj.get("game_id") != current.game_id or obj.get("instance_id") != current.instance_id:
			return
		if kind == "readiness" and obj.get("turn", 0) > _expected_turn:
			_request_snapshot()
		elif kind == "readiness" and obj.get("turn") == _expected_turn and _presenting:
			_queued_readiness = obj.duplicate(true)
		else:
			units.receive_submission_status(obj)
		return
	if state.get("game_id", result.get("match_id")) != current.game_id \
			or state.get("instance_id", result.get("instance_id")) != current.instance_id:
		return
	if _syncing:
		if kind == "snapshot" and state.get("turn", 0) >= units.turn_number \
				and state.get("observer_group") == units.multiplayer_my_group and state.has("groups"):
			_restore(state)
		return
	if _closed or kind != "game_state":
		return
	if result.has("version") and (result.get("match_id") != current.game_id \
			or result.get("instance_id") != current.instance_id or result.get("observer_group") != units.multiplayer_my_group):
		return
	var terminal: bool = state.get("phase") == "terminal"
	var resolved := int(result.get("resolved_turn", state.get("turn", 0) - (0 if terminal else 1)))
	if not obj.has("turn_result"):
		if state.get("turn", 0) > _expected_turn or terminal:
			_request_snapshot()
		return
	if resolved < _expected_turn:
		return
	if resolved > _expected_turn or state.get("turn") != resolved + (0 if terminal else 1) or not state.has("groups"):
		_request_snapshot()
		return

	# Reserve the turn before yielding, so retries can't enter the queue.
	_expected_turn += 1
	_closed = terminal
	_updates.append(obj.duplicate(true))
	if _presenting:
		return
	_presenting = true
	var generation := _generation
	if units.replaying:
		await EventBus.replay_finished
	while generation == _generation and not _updates.is_empty():
		var update: Dictionary = _updates.pop_front()
		await units.play_resolved_turn(update.turn_result, update.state)
	if generation == _generation:
		_presenting = false
		if not _queued_readiness.is_empty() and not _closed:
			units.receive_submission_status(_queued_readiness)
			_queued_readiness = {}


func _disconnect_match() -> void:
	_disconnected = true
	_interrupt("Match interrupted. A player disconnected.")


func _interrupt(detail: String) -> void:
	_generation += 1
	_updates.clear()
	_queued_readiness = {}
	_presenting = false
	units.replay_terminal = false
	units.battle_phase = BattlePhase.Phase.SUSPENDED
	units.submission_changed.emit(detail)
	if units.playback.is_playing():
		units.playback.abort()


func _request_snapshot() -> void:
	_syncing = true
	_interrupt("Synchronizing match…")
	var current := MultiplayerState.pending_battle_state
	var request := {type = "request_snapshot", game_id = current.game_id, instance_id = current.instance_id}
	if MultiplayerState.is_host:
		GameServer.receive_host_packet(request)
	else:
		GameServer.server_receive_packet.rpc_id(1, request)


func _restore(state: Dictionary, restart := false) -> void:
	var generation := _generation
	if units.replaying:
		await EventBus.replay_finished
	elif units.playback.is_playing():
		await units.playback.finished
	if generation != _generation or not _syncing:
		return
	_syncing = false
	_expected_turn = state.turn
	_closed = state.phase == "terminal"
	MultiplayerState.pending_battle_state = state
	if restart:
		units.apply_multiplayer_state(state)
		units.start_battle()
	else:
		units.apply_server_state(state)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP and event.pressed:
			_zoom_camera(1)
			get_viewport().set_input_as_handled()
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN and event.pressed:
			_zoom_camera(-1)
			get_viewport().set_input_as_handled()
		elif event.button_index == MOUSE_BUTTON_MIDDLE:
			_panning = event.pressed
			get_viewport().set_input_as_handled()
	elif event is InputEventMouseMotion and _panning:
		camera.position -= event.relative / camera.zoom.x
		get_viewport().set_input_as_handled()
	elif event is InputEventKey:
		if event.pressed:
			var delta := Vector2.ZERO
			if event.keycode in [KEY_W, KEY_UP]:
				delta.y = -1
			elif event.keycode in [KEY_S, KEY_DOWN]:
				delta.y = 1
			elif event.keycode in [KEY_A, KEY_LEFT]:
				delta.x = -1
			elif event.keycode in [KEY_D, KEY_RIGHT]:
				delta.x = 1
			if delta != Vector2.ZERO:
				camera.position += delta * SCROLL_SPEED
				get_viewport().set_input_as_handled()

func _zoom_camera(direction: int) -> void:
	var target := camera.zoom.x + direction * ZOOM_STEP
	target = clampf(target, ZOOM_MIN, ZOOM_MAX)
	camera.zoom = Vector2(target, target)
