extends Node
## Multiplayer game server using ENet (Godot MultiplayerAPI).
## Phase 1: one game, create_game / join_game, turn execution, broadcast state.
## Run this scene to host. Clients connect via ENet and send protocol messages via server_receive_packet().
## On client, connect to server_message_received to handle incoming messages.

signal server_message_received(obj: Dictionary)
## Emitted when the host (player 1) should receive a message; used when host is also a player.
signal host_message_received(obj: Dictionary)
## Emitted when the list of connected players (or their names) changes. Host can use get_connected_players().
signal connected_players_changed()

const PORT := 8081
const MAX_CLIENTS := 16
const HOST_PEER_ID := 0  # Sentinel: host has no real peer, we use 0 and deliver via signal

var _peer  # ENetMultiplayerPeer
var _next_player_id: int = 1
var _next_game_id: int = 1
var _peer_id_to_player_id: Dictionary = {}
var _player_id_to_peer_id: Dictionary = {}
var _player_id_to_username: Dictionary = {}
var _games: Dictionary = {}
var _short_code_to_game_id: Dictionary = {}
var _player_game_id: Dictionary = {}

func _ready() -> void:
	# Server is started by the host scene via start_server(). Clients use join_server().
	pass


## Call from the host scene (e.g. lobby _setup_host) to start listening. Pass ShareLabel to show IP.
func start_server(share_label: Node = null, port := PORT, bind_ip := "*") -> void:
	if _peer != null:
		return
	_peer = ENetMultiplayerPeer.new()
	_peer.set_bind_ip(bind_ip)
	var err: int = _peer.create_server(port, MAX_CLIENTS)
	if err != OK:
		push_error("Server failed to listen on port %d: %s" % [port, error_string(err)])
		return
	multiplayer.multiplayer_peer = _peer
	multiplayer.peer_connected.connect(_on_peer_connected)
	multiplayer.peer_disconnected.connect(_on_peer_disconnected)
	port = _peer.host.get_local_port()
	print("Hex strategy game server (ENet) listening on port %d" % port)
	if share_label is Label:
		var local_ip: String = _get_local_ip()
		share_label.text = "Share with friend:\n%s:%d\n\n(Port 8081 must be open if they're on another network)" % [local_ip, port]
	register_host_player()


func _get_local_ip() -> String:
	var addrs: PackedStringArray = IP.get_local_addresses()
	for a in addrs:
		if not a.begins_with("127.") and not a.begins_with("::"):
			return a
	return "127.0.0.1"


## Register the host as player 1 so they can use the lobby UI in the same process.
func register_host_player() -> void:
	_peer_id_to_player_id[HOST_PEER_ID] = 1
	_player_id_to_peer_id[1] = HOST_PEER_ID
	_next_player_id = 2
	print("Host registered as player 1")
	connected_players_changed.emit()


## Returns an array of { player_id: int, username: String } for all connected players (including host).
func get_connected_players() -> Array:
	var out: Array = []
	for player_id in _player_id_to_peer_id:
		var name_str: String = _player_id_to_username.get(player_id, "")
		if name_str.is_empty():
			name_str = "(no name)" if player_id != 1 else "(host)"
		out.append({ player_id = player_id, username = name_str })
	out.sort_custom(func(a, b): return a.player_id < b.player_id)
	return out


## Host sends a packet locally (no RPC). Call from lobby when host is also a player.
func receive_host_packet(msg: Dictionary) -> void:
	_handle_message_dict(1, msg)


## Call from a client scene to connect to a host. Use server_receive_packet.rpc_id(1, msg) to send.
func join_server(host: String = "127.0.0.1", port: int = PORT) -> Error:
	if _peer != null:
		return ERR_ALREADY_IN_USE
	_peer = ENetMultiplayerPeer.new()
	var err: int = _peer.create_client(host, port)
	if err != OK:
		return err
	multiplayer.multiplayer_peer = _peer
	print("ENet client connecting to %s:%d" % [host, port])
	return OK


func _initialize_match(game: Dictionary, seats: Dictionary) -> void:
	var scenario := Scenarios.get_scenario_by_id(game.scenario_id)
	var opening := MatchOpening.new(scenario, game.game_id)
	var position := opening.state()
	for group in position.groups:
		group.ai = false
	game.session = MatchSession.new(position, game.game_id, opening.instance_id, scenario.get("max_turns", 0))
	game.merge(position, true)
	game.instance_id = opening.instance_id
	game.scenario_id = scenario.id
	game.phase = "planning"
	game.outcome = {}
	game.player_actions = {}
	game.accepted = {}
	for group in game.groups:
		group.player_id = seats.get(group.name)


func _generate_short_code() -> String:
	var chars := "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
	var code := ""
	for i in 6:
		code += chars[randi() % chars.length()]
	return code


func _serialize_game_state(game: Dictionary) -> Dictionary:
	var groups_ser: Array = []
	for g in game.groups:
		groups_ser.append({
			name = g.name,
			ai = g.get("ai", false),
			player_id = g.get("player_id"),
			units = g.units.duplicate(true),
			resources = g.get("resources", {}).duplicate(true)
		})
	return {
		game_id = game.game_id,
		instance_id = game.instance_id,
		hex_radius = game.hex_radius,
		short_code = game.short_code,
		scenario_id = game.scenario_id,
		phase = game.phase,
		turn = game.turn,
		groups = groups_ser,
		tile_resources = game.get("tile_resources", {}).duplicate(true),
		ready_groups = game.player_actions.keys(),
		roster = _build_roster(game)
	}


func _build_roster(game: Dictionary) -> Array:
	var roster: Array = []
	for g in game.groups:
		var pid = g.get("player_id")
		var group_name: String = str(g.get("name", ""))
		if pid != null:
			var username: String = _player_id_to_username.get(pid, "(no name)")
			if pid == 1:
				username = username + " (host)"
			roster.append({ group = group_name, username = username })
		else:
			roster.append({ group = group_name, username = "(waiting...)" })
	return roster


## Automatically assign any connected, game-less players to open human groups in this game.
func _auto_fill_game_with_waiting_players(game: Dictionary) -> void:
	var waiting: Array = []
	for player_id in _player_id_to_peer_id:
		if _player_game_id.get(player_id, "") == "":
			waiting.append(player_id)
	if waiting.is_empty():
		return
	waiting.sort()

	var assigned: Array = []
	var idx := 0
	for g in game.groups:
		if g.get("ai", false):
			continue
		if g.get("player_id") != null:
			continue
		if idx >= waiting.size():
			break
		var pid: int = waiting[idx]
		g.player_id = pid
		_player_game_id[pid] = game.game_id
		assigned.append({ player_id = pid, group = g.name })
		idx += 1

	for entry in assigned:
		var pid: int = entry.player_id
		var gname: String = entry.group
		_send_to_player(pid, {
			type = "game_joined",
			game_id = game.game_id,
			your_group = gname,
			scenario_id = game.scenario_id
		})

	if assigned.size() > 0:
		game.status = "playing"
		game.phase = "planning"
		_broadcast_to_game(game, { type = "game_state", state = _serialize_game_state(game) })


func _broadcast_to_game(game: Dictionary, msg: Dictionary) -> void:
	var player_ids: Array = []
	for g in game.groups:
		var pid = g.get("player_id")
		if pid != null:
			player_ids.append(pid)
	# Send to remote clients first; then deliver to host. Otherwise the host's
	# scene change on launch_battle would leave the tree before RPCs reach clients.
	for pid in player_ids:
		var peer_id: int = _player_id_to_peer_id.get(pid, -1)
		if peer_id > 0:
			client_receive_message.rpc_id(peer_id, msg)
	for pid in player_ids:
		var peer_id: int = _player_id_to_peer_id.get(pid, -1)
		if peer_id == HOST_PEER_ID:
			host_message_received.emit(msg)
			break


func _send_to_player(player_id: int, msg: Dictionary) -> void:
	var peer_id: int = _player_id_to_peer_id.get(player_id, -1)
	if peer_id == HOST_PEER_ID:
		host_message_received.emit(msg)
		return
	if peer_id < 0:
		return
	client_receive_message.rpc_id(peer_id, msg)


func _all_human_groups_ready(game: Dictionary) -> bool:
	print("[READY_CHECK] game_id=%s" % game.game_id)
	for group in game.groups:
		if group.get("ai", false):
			continue
		var gname: String = str(group.get("name", ""))
		var active_units: Array = group.units.filter(func(u): return u.get("health", 0) > 0)
		var actions: Array = game.player_actions.get(gname, [])
		var ready: bool = true
		if not active_units.is_empty() and actions.is_empty():
			ready = false
		print("  group=%s active_units=%d actions=%d ready=%s" % [gname, active_units.size(), actions.size(), str(ready)])
		if not ready:
			return false
	return true


func _on_peer_connected(peer_id: int) -> void:
	var player_id: int = _next_player_id
	_next_player_id += 1
	_peer_id_to_player_id[peer_id] = player_id
	_player_id_to_peer_id[player_id] = peer_id
	print("Client connected (peer %d) -> player %d" % [peer_id, player_id])
	connected_players_changed.emit()


func _on_peer_disconnected(peer_id: int) -> void:
	var player_id: int = _peer_id_to_player_id.get(peer_id, -1)
	_peer_id_to_player_id.erase(peer_id)
	if player_id >= 0:
		_player_id_to_peer_id.erase(player_id)
		_player_id_to_username.erase(player_id)
	var gid: String = _player_game_id.get(player_id, "")
	if gid != "":
		_player_game_id.erase(player_id)
		var game: Dictionary = _games[gid]
		game.phase = "interrupted"
		_broadcast_to_game(game, {type = "interrupted", game_id = gid, instance_id = game.instance_id})
	print("Client disconnected (peer %d, player %d)" % [peer_id, player_id])
	connected_players_changed.emit()


## Called by clients to send a protocol message (create_game, join_game, submit_actions, etc.)
@rpc("any_peer", "reliable")
func server_receive_packet(msg: Dictionary) -> void:
	var peer_id: int = multiplayer.get_remote_sender_id()
	var player_id: int = _peer_id_to_player_id.get(peer_id, -1)
	if player_id < 0:
		return
	_handle_message_dict(player_id, msg)


## Called on clients when server sends a message. Emits server_message_received so UI can react.
@rpc("authority", "reliable")
func client_receive_message(obj: Dictionary) -> void:
	server_message_received.emit(obj)


func _handle_message_dict(player_id: int, msg: Dictionary) -> void:
	var msg_type: String = str(msg.get("type", ""))
	match msg_type:
		"username":
			_player_id_to_username[player_id] = str(msg.get("username", "Player"))
			connected_players_changed.emit()
			_send_to_player(player_id, {
				type = "welcome",
				player_id = player_id,
				session_id = "sess_%d_%d" % [player_id, Time.get_ticks_msec()],
				message = "Connected. Use create_game or join_game."
			})
			var games_list: Array = []
			for gid in _games:
				var game = _games[gid]
				if game.get("game_id"):
					var count: int = 0
					var max_players: int = 0
					for g in game.groups:
						if not g.get("ai", false):
							max_players += 1
							if g.get("player_id") != null:
								count += 1
					games_list.append({
						game_id = game.game_id,
						short_code = game.short_code,
						scenario_id = game.scenario_id,
						player_count = count,
						max_players = max_players,
						status = game.get("status", "")
					})
			_send_to_player(player_id, { type = "lobby", games = games_list })
		"create_game":
			if player_id != 1:
				_send_to_player(player_id, { type = "error", message = "Only the host can create a game" })
				return
			if _player_game_id.get(player_id, "") != "":
				_send_to_player(player_id, { type = "error", message = "Already in a game" })
				return
			var scenario_id: String = str(msg.get("scenario_id", "default"))
			var game: Dictionary = _create_game(scenario_id, player_id)
			_player_game_id[player_id] = game.game_id
			_send_to_player(player_id, {
				type = "game_created",
				game_id = game.game_id,
				short_code = game.short_code,
				scenario_id = game.scenario_id,
				your_group = game.groups[0].name
			})
			_send_to_player(player_id, { type = "game_state", state = _serialize_game_state(game) })
			_auto_fill_game_with_waiting_players(game)
		"join_game":
			if _player_game_id.get(player_id, "") != "":
				_send_to_player(player_id, { type = "error", message = "Already in a game" })
				return
			var game_id_or_code: String = str(msg.get("game_id", msg.get("short_code", "")))
			var gid: String = _short_code_to_game_id.get(game_id_or_code, game_id_or_code)
			var game = _games.get(gid)
			if game == null:
				_send_to_player(player_id, { type = "error", message = "Game not found" })
				return
			var open_group = null
			for g in game.groups:
				if not g.get("ai", false) and g.get("player_id") == null:
					open_group = g
					break
			if open_group == null:
				_send_to_player(player_id, { type = "error", message = "Game is full" })
				return
			open_group.player_id = player_id
			_player_game_id[player_id] = game.game_id
			game.status = "playing"
			game.phase = "planning"
			_send_to_player(player_id, {
				type = "game_joined",
				game_id = game.game_id,
				your_group = open_group.name,
				scenario_id = game.scenario_id
			})
			_broadcast_to_game(game, { type = "game_state", state = _serialize_game_state(game) })
		"request_snapshot":
			var game: Dictionary = _games.get(_player_game_id.get(player_id, ""), {})
			if game.is_empty() or game.game_id != msg.get("game_id") or game.instance_id != msg.get("instance_id"):
				return
			for group in game.groups:
				if group.player_id == player_id:
					var view := PlayerTurnView.snapshot(game.session.state(), group.name)
					_send_to_player(player_id, {type = "snapshot", state = _player_state(game, view)})
					return
		"submit_actions":
			_submit_actions(player_id, msg)
		"restart":
			var gid: String = _player_game_id.get(player_id, "")
			if gid == "":
				return
			var game = _games.get(gid)
			if game == null:
				return
			if player_id != 1 or msg.get("game_id") != gid or msg.get("instance_id") != game.instance_id:
				return
			var previous: String = game.instance_id
			var seats := {}
			for group in game.groups:
				seats[group.name] = group.player_id
			_initialize_match(game, seats)
			_broadcast_to_game(game, {type = "game_state", previous_instance_id = previous, state = _serialize_game_state(game)})
		"launch_battle":
			if player_id != 1:
				_send_to_player(player_id, { type = "error", message = "Only the host can start the game" })
				return
			var gid: String = _player_game_id.get(player_id, "")
			if gid == "":
				_send_to_player(player_id, { type = "error", message = "Not in a game" })
				return
			var game = _games.get(gid)
			if game == null:
				return
			_broadcast_to_game(game, { type = "launch_battle", state = _serialize_game_state(game) })
		_:
			_send_to_player(player_id, { type = "error", message = "Unknown message type: %s" % msg_type })


func _create_game(scenario_id: String, host_player_id: int) -> Dictionary:
	var game_id := str(_next_game_id)
	_next_game_id += 1
	var short_code := _generate_short_code()
	_short_code_to_game_id[short_code] = game_id

	var game := {
		game_id = game_id,
		short_code = short_code,
		scenario_id = scenario_id,
		status = "waiting"
	}
	_initialize_match(game, {})
	game.groups[0].player_id = host_player_id
	_games[game_id] = game
	return game


func _submission_reply(player_id: int, msg: Dictionary, error := "") -> void:
	_send_to_player(player_id, {
		type = "submission_accepted" if error.is_empty() else "submission_rejected",
		game_id = msg.get("game_id"), instance_id = msg.get("instance_id"), turn = msg.get("turn"),
		group = msg.get("group"), player_id = player_id, attempt = msg.get("attempt"), message = error
	})


func _submit_actions(player_id: int, msg: Dictionary) -> void:
	var game: Dictionary = _games.get(_player_game_id.get(player_id, ""), {})
	if game.is_empty() or msg.get("game_id") != game.game_id or msg.get("instance_id") != game.instance_id \
			or not msg.get("turn") is int or msg.get("player_id") != player_id:
		_submission_reply(player_id, msg, "Invalid match, player or turn")
		return
	for group in game.groups:
		if group.player_id != player_id or group.name != msg.get("group"):
			continue
		var orders: Dictionary = game.accepted.get(msg.turn, {})
		if orders.has(player_id):
			# A lost acknowledgement can arrive after the turn has already resolved.
			_submission_reply(player_id, msg, "" if orders[player_id] == msg.get("actions") else "Orders already locked")
			return
		if msg.turn != game.turn or game.phase != "planning":
			_submission_reply(player_id, msg, "Turn closed")
			return
		var error := _validate_orders(game, group, msg.get("actions"))
		if not error.is_empty():
			_submission_reply(player_id, msg, error)
			return
		orders[player_id] = msg.actions.duplicate(true)
		game.accepted[msg.turn] = orders
		game.player_actions[group.name] = msg.actions.duplicate(true)
		_submission_reply(player_id, msg)
		_broadcast_to_game(game, {
			type = "readiness", game_id = game.game_id, instance_id = game.instance_id,
			turn = game.turn, ready_groups = game.player_actions.keys()
		})
		_execute_if_ready(game)
		return
	_submission_reply(player_id, msg, "Wrong side")


func _valid_cell(cell: Variant) -> bool:
	return cell is Array and cell.size() == 2 and cell[0] is int and cell[1] is int


func _validate_orders(game: Dictionary, group: Dictionary, actions: Variant) -> String:
	var alive: int = group.units.filter(func(u): return u.health > 0).size()
	if not actions is Array or actions.is_empty() or actions.size() != alive:
		return "Choose one action per active unit"
	var seen := {}
	for action in actions:
		if not action is Dictionary or not action.get("unit_id") is int or seen.has(action.unit_id) \
				or not action.get("action_key") is String or not _valid_cell(action.get("end_point")) \
				or not action.get("path") is Array or not action.path.all(_valid_cell):
			return "Invalid unit or action"
		seen[action.unit_id] = true
		var result := ServerTurnExecutor.validate_action(game, action, group.name)
		if not result.valid:
			return result.error
	return ""


func _execute_if_ready(game: Dictionary) -> void:
	if game.phase != "planning" or not _all_human_groups_ready(game):
		return
	game.phase = "executing"
	var session: MatchSession = game.session
	var result := session.submit(game.player_actions)
	if result == null:
		game.phase = "failed"
		_broadcast_to_game(game, {
			type = "resolution_failed", game_id = game.game_id, instance_id = game.instance_id,
			turn = game.turn, message = session.error
		})
		return

	var seats := {}
	for group in game.groups:
		seats[group.name] = group.player_id
	game.merge(session.state(), true)
	game.outcome = result.outcome
	game.phase = "terminal" if session.closed else "planning"
	game.player_actions = {}
	for group in game.groups:
		group.player_id = seats[group.name]

	# Prepare detached messages before calling the synchronous host handler.
	var deliveries := {}
	for group in game.groups:
		if group.player_id == null:
			continue
		var view := PlayerTurnView.prepare(result, group.name)
		var state := _player_state(game, view.final_state)
		deliveries[group.player_id] = {
			type = "game_state", state = state, turn_result = PlayerTurnView.to_dict(view)
		}
	for player_id in deliveries:
		if _player_id_to_peer_id.get(player_id) != HOST_PEER_ID:
			_send_to_player(player_id, deliveries[player_id])
	for player_id in deliveries:
		if _player_id_to_peer_id.get(player_id) == HOST_PEER_ID:
			_send_to_player(player_id, deliveries[player_id])

func _player_state(game: Dictionary, view: Dictionary) -> Dictionary:
	var state := _serialize_game_state(game)
	state.merge(view.duplicate(true), true)
	for side in state.groups:
		for seat in game.groups:
			if seat.name == side.name:
				side.player_id = seat.player_id
				side.ai = false
	if game.phase == "terminal":
		state.outcome = game.outcome.duplicate(true)
	return state
