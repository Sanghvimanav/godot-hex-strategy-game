extends RefCounted
## Tests for ServerTurnExecutor: validate_action, execute_turn delegation.

const ServerTurnExecutor = preload("res://src/server/server_turn_executor.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")

static func run_all(tests: Node) -> bool:
	var ok := _test_restart_opening(tests)
	ok = await _test_last_survivor(tests) and ok
	if ServerTurnExecutor.validate_action(_make_game_state(), {
		unit_id = 2, action_key = "attack_passive", path = [], end_point = [-1, 1]
	}, "zerg").valid:
		tests._fail("Automatic passive triggers cannot be submitted as a player order")
		ok = false
	ok = _test_submission(tests) and ok
	ok = await _test_remote_submission(tests) and ok
	ok = _test_validate_action_valid_move(tests) and ok
	ok = _test_validate_action_invalid_path(tests) and ok
	ok = _test_validate_action_unit_not_found(tests) and ok
	ok = _test_validate_action_dead_unit(tests) and ok
	ok = _test_validate_action_target_out_of_range(tests) and ok
	ok = _test_validate_action_scout_attack_ray_range_window(tests) and ok
	ok = _test_validate_action_extract_requires_resource(tests) and ok
	ok = _test_validate_action_spawn_scout_requires_people(tests) and ok
	ok = _test_execute_turn_delegates_to_core(tests) and ok
	return ok

static func _make_game_state() -> Dictionary:
	return {
		"groups": [
			{ "name": "terran", "ai": false, "units": [
				{ "unit_id": 1, "def_path": "res://src/unit/definitions/marine.tres", "cell": [1, 0], "health": 3, "max_health": 3, "energy": 0, "max_energy": 0 }
			]},
			{ "name": "zerg", "ai": false, "units": [
				{ "unit_id": 2, "def_path": "res://src/unit/definitions/zergling.tres", "cell": [-1, 1], "health": 1, "max_health": 1, "energy": 0, "max_energy": 0 }
			]}
		]
	}

static func _make_scout_game_state() -> Dictionary:
	return {
		"groups": [
			{ "name": "terran", "ai": false, "units": [
				{ "unit_id": 1, "def_path": "res://src/unit/definitions/scout.tres", "cell": [0, 0], "health": 2, "max_health": 2, "energy": 0, "max_energy": 0 }
			]},
			{ "name": "zerg", "ai": false, "units": [
				{ "unit_id": 2, "def_path": "res://src/unit/definitions/marine.tres", "cell": [3, 0], "health": 3, "max_health": 3, "energy": 0, "max_energy": 0 }
			]}
		]
	}

static func _test_validate_action_valid_move(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action valid move")
	var game_state := _make_game_state()
	var expected_path := HexGrid.build_path_to(1, 0, 2, 0)
	var path_arr: Array = []
	for p in expected_path:
		path_arr.append([int(p.x), int(p.y)])
	var action := {
		"unit_id": 1,
		"action_key": "move_short",
		"path": path_arr,
		"end_point": [2, 0]
	}
	var result := ServerTurnExecutor.validate_action(game_state, action, "terran")
	if not result.get("valid", false):
		tests._fail("valid move should pass validation: %s" % result.get("error", ""))
		return false
	tests._pass("validate_action valid move")
	return true

static func _test_validate_action_invalid_path(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action invalid path")
	var game_state := _make_game_state()
	var action := {
		"unit_id": 1,
		"action_key": "move_short",
		"path": [[99, 99]],
		"end_point": [2, 0]
	}
	var result := ServerTurnExecutor.validate_action(game_state, action, "terran")
	if result.get("valid", false):
		tests._fail("invalid path should fail validation")
		return false
	if "Invalid path" not in str(result.get("error", "")):
		tests._fail("invalid path should return Invalid path error, got %s" % result.get("error", ""))
		return false
	tests._pass("validate_action invalid path")
	return true

static func _test_validate_action_unit_not_found(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action unit not found")
	var game_state := _make_game_state()
	var action := {
		"unit_id": 999,
		"action_key": "move_short",
		"path": [],
		"end_point": [2, 0]
	}
	var result := ServerTurnExecutor.validate_action(game_state, action, "terran")
	if result.get("valid", false):
		tests._fail("unit not found should fail validation")
		return false
	if "Unit not found" not in str(result.get("error", "")):
		tests._fail("unit not found should return Unit not found error, got %s" % result.get("error", ""))
		return false
	tests._pass("validate_action unit not found")
	return true

static func _test_validate_action_dead_unit(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action dead unit")
	var game_state := _make_game_state()
	game_state["groups"][0]["units"][0]["health"] = 0
	var action := {
		"unit_id": 1,
		"action_key": "move_short",
		"path": [],
		"end_point": [2, 0]
	}
	var result := ServerTurnExecutor.validate_action(game_state, action, "terran")
	if result.get("valid", false):
		tests._fail("dead unit should fail validation")
		return false
	if "dead" not in str(result.get("error", "")).to_lower():
		tests._fail("dead unit should return dead-related error, got %s" % result.get("error", ""))
		return false
	tests._pass("validate_action dead unit")
	return true

static func _test_validate_action_target_out_of_range(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action target out of range")
	var game_state := _make_game_state()
	var action := {
		"unit_id": 1,
		"action_key": "attack_short",
		"path": [],
		"end_point": [10, 10]
	}
	var result := ServerTurnExecutor.validate_action(game_state, action, "terran")
	if result.get("valid", false):
		tests._fail("target out of range should fail validation")
		return false
	if "range" not in str(result.get("error", "")).to_lower():
		tests._fail("out of range should return range-related error, got %s" % result.get("error", ""))
		return false
	tests._pass("validate_action target out of range")
	return true

static func _test_validate_action_scout_attack_ray_range_window(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action scout attack_ray range window (1-2)")
	var game_state := _make_scout_game_state()

	var at_dist_1 := {
		"unit_id": 1,
		"action_key": "attack_ray",
		"path": [],
		"end_point": [1, 0]
	}
	var d1_result := ServerTurnExecutor.validate_action(game_state, at_dist_1, "terran")
	if not d1_result.get("valid", false):
		tests._fail("scout attack_ray at distance 1 should pass validation: %s" % d1_result.get("error", ""))
		return false

	var at_dist_2 := {
		"unit_id": 1,
		"action_key": "attack_ray",
		"path": [],
		"end_point": [2, 0]
	}
	var d2_result := ServerTurnExecutor.validate_action(game_state, at_dist_2, "terran")
	if not d2_result.get("valid", false):
		tests._fail("scout attack_ray at distance 2 should pass validation: %s" % d2_result.get("error", ""))
		return false

	var too_far_3 := {
		"unit_id": 1,
		"action_key": "attack_ray",
		"path": [],
		"end_point": [3, 0]
	}
	var d3_result := ServerTurnExecutor.validate_action(game_state, too_far_3, "terran")
	if d3_result.get("valid", false):
		tests._fail("scout attack_ray at distance 3 should fail validation")
		return false

	var too_far_4 := {
		"unit_id": 1,
		"action_key": "attack_ray",
		"path": [],
		"end_point": [4, 0]
	}
	var d4_result := ServerTurnExecutor.validate_action(game_state, too_far_4, "terran")
	if d4_result.get("valid", false):
		tests._fail("scout attack_ray at distance 4 should fail validation")
		return false
	tests._pass("validate_action scout attack_ray range window (1-2)")
	return true

static func _test_validate_action_extract_requires_resource(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action mine_crystal requires crystal on unit tile")
	var game_state := {
		"groups": [
			{ "name": "terran", "ai": false, "units": [
				{ "unit_id": 1, "def_path": "res://src/unit/definitions/excavator.tres", "cell": [0, 0], "health": 2, "max_health": 2, "energy": 3, "max_energy": 3 }
			]},
			{ "name": "zerg", "ai": false, "units": [] }
		],
		"tile_resources": {}
	}
	var extract_action := {
		"unit_id": 1,
		"action_key": "mine_crystal",
		"path": [],
		"end_point": [0, 0]
	}
	var fail_result := ServerTurnExecutor.validate_action(game_state, extract_action, "terran")
	if fail_result.get("valid", false):
		tests._fail("mine_crystal should fail when tile has no resource")
		return false
	game_state["tile_resources"] = {
		HexGrid.get_cell_key(0, 0): { "amount": 1, "max_amount": 1, "resource_type": "crystal" }
	}
	var ok_result := ServerTurnExecutor.validate_action(game_state, extract_action, "terran")
	if not ok_result.get("valid", false):
		tests._fail("mine_crystal should pass when tile has crystal: %s" % ok_result.get("error", ""))
		return false
	tests._pass("validate_action mine_crystal requires crystal resource")
	return true

static func _test_validate_action_spawn_scout_requires_people(tests: Node) -> bool:
	tests._log("test_server_turn_executor: validate_action spawn_scout requires 3 people")
	var game_state := {
		"groups": [
			{ "name": "terran", "ai": false, "resources": { "people": 2 }, "units": [
				{ "unit_id": 1, "def_path": "res://src/unit/definitions/terran_base.tres", "cell": [0, 0], "health": 6, "max_health": 6, "energy": 5, "max_energy": 5 }
			]},
			{ "name": "zerg", "ai": false, "units": [] }
		]
	}
	var spawn_action := {
		"unit_id": 1,
		"action_key": "spawn_scout",
		"path": [],
		"end_point": [0, 0]
	}
	var fail_result := ServerTurnExecutor.validate_action(game_state, spawn_action, "terran")
	if fail_result.get("valid", false):
		tests._fail("spawn_scout should fail when people < 3")
		return false
	var groups_after_fail: Array = game_state.get("groups", [])
	var player_group_after_fail: Dictionary = groups_after_fail[0]
	var resources_after_fail: Dictionary = player_group_after_fail.get("resources", {})
	resources_after_fail["people"] = 3
	player_group_after_fail["resources"] = resources_after_fail
	groups_after_fail[0] = player_group_after_fail
	game_state["groups"] = groups_after_fail
	var ok_result := ServerTurnExecutor.validate_action(game_state, spawn_action, "terran")
	if not ok_result.get("valid", false):
		tests._fail("spawn_scout should pass when people >= 3: %s" % ok_result.get("error", ""))
		return false
	tests._pass("validate_action spawn_scout requires 3 people")
	return true

static func _test_execute_turn_delegates_to_core(tests: Node) -> bool:
	tests._log("test_server_turn_executor: execute_turn delegates to core")
	var game_state := _make_game_state()
	var player_actions := {
		"terran": [{ "unit_id": 1, "action_key": "attack_short", "path": [], "end_point": [0, 0] }],
		"zerg": []
	}
	var core_result := TurnExecutionCore.execute_turn(game_state.duplicate(true), player_actions.duplicate(true))
	var server_result := ServerTurnExecutor.execute_turn(game_state.duplicate(true), player_actions.duplicate(true))
	if core_result.died_ids != server_result.died_ids:
		tests._fail("ServerTurnExecutor.execute_turn should match TurnExecutionCore died_ids")
		return false
	if core_result.actions.size() != server_result.actions.size():
		tests._fail("ServerTurnExecutor.execute_turn should match TurnExecutionCore actions size")
		return false
	tests._pass("execute_turn delegates to core")
	return true

static func _test_restart_opening(tests: Node) -> bool:
	var server := preload("res://src/server/game_server.gd").new()
	server.register_host_player()
	var states := []
	server.host_message_received.connect(func(message):
		if message.type == "game_state":
			states.append(message.state)
	)
	server.receive_host_packet({"type": "create_game", "scenario_id": "eval_phase_fastmove_contact_zergling_vs_scout_hp1"})
	var restart := {type = "restart", game_id = states[0].game_id, instance_id = states[0].instance_id}
	server.receive_host_packet(restart)
	server.receive_host_packet(restart)
	server.free()
	if states.size() != 2 or states[0].game_id != states[1].game_id \
		or states[0].get("instance_id", "") == states[1].get("instance_id", "") \
		or states[0].groups != states[1].groups or states[0].groups[0].player_id != 1 \
		or states[0].groups[1].units[0].health != 1:
		tests._fail("Restart must retain seats and scenario HP in a fresh instance of the same lobby")
		return false
	tests._pass("Server restarts with the configured opening in a new match instance")
	return true


static func _test_submission(tests: Node) -> bool:
	var server := preload("res://src/server/game_server.gd").new()
	server.register_host_player()
	var messages := []
	server.host_message_received.connect(messages.append)
	server.receive_host_packet({"type": "create_game", "scenario_id": "eval_phase_fastmove_contact_zergling_vs_scout_hp1"})
	var state: Dictionary = messages.back().state
	var submit := {
		type = "submit_actions", game_id = state.game_id, instance_id = state.instance_id,
		turn = state.turn, group = "terran", player_id = 1,
		actions = [{unit_id = state.groups[0].units[0].unit_id, action_key = "rest_no_energy", path = [], end_point = [0, 0]}]
	}
	messages.clear()
	for change in [{turn = 0}, {group = "zerg"}, {player_id = 2}, {game_id = "other"}, {actions = []}]:
		server.receive_host_packet(submit.merged(change, true))
	server.receive_host_packet({type = "submit_actions", actions = submit.actions})
	server.receive_host_packet(submit)
	server.receive_host_packet(submit.duplicate(true))
	submit.actions[0].action_key = "attack_ray"
	server.receive_host_packet(submit)
	server.receive_host_packet({type = "restart", game_id = state.game_id, instance_id = state.instance_id})
	server.receive_host_packet(submit)
	server.free()
	var types := messages.map(func(m): return m.type)
	if types != ["submission_rejected", "submission_rejected", "submission_rejected",
			"submission_rejected", "submission_rejected", "submission_rejected",
			"submission_accepted", "readiness", "submission_accepted", "submission_rejected",
			"game_state", "submission_rejected"] or messages[7].ready_groups != ["terran"] \
			or messages[7].has("state") or messages[7].has("actions") or messages[10].state.has("player_actions"):
		tests._fail("Only scoped host orders may lock, retry and publish readiness. Got %s" % [types])
		return false
	tests._pass("Host submission locks once per match instance and turn")
	return true


static func _poll_until(server: MultiplayerAPI, client: MultiplayerAPI, done: Callable) -> bool:
	var deadline := Time.get_ticks_msec() + 2000
	while not done.call() and Time.get_ticks_msec() < deadline:
		client.poll()
		server.poll()
		OS.delay_msec(1)
	return done.call()


# Each opening differs only by the instance ID. A launch while waiting must
# reveal the same readiness for either private order, including after retries.
static func _waiting_messages(tests: Node, server: Node, host: MultiplayerAPI, client: MultiplayerAPI,
		messages: Array, host_messages: Array, remote: bool, move: bool) -> bool:
	var state: Dictionary = messages.back().state
	var host_state: Dictionary = host_messages.back().state
	var group: Dictionary = state.groups[1] if remote else host_state.groups[0]
	var action := {
		unit_id = group.units[0].unit_id, action_key = "reload" if remote else "rest_no_energy",
		path = [], end_point = group.units[0].cell
	}
	if move:
		action.action_key = "fast_move" if remote else "move_short"
		action.path = [[0, 1]]
		action.end_point = [0, 1]
	var packet := {
		type = "submit_actions", game_id = state.game_id, instance_id = state.instance_id,
		group = group.name, player_id = group.player_id, turn = state.turn, actions = [action]
	}
	messages.clear()
	host_messages.clear()
	for request in [packet, packet, packet.merged({actions = []}, true)]:
		if remote:
			GameServer.server_receive_packet.rpc_id(1, request)
		else:
			server.receive_host_packet(request)
	var personal := messages if remote else host_messages
	var opponent := host_messages if remote else messages
	if not _poll_until(host, client, func(): return personal.size() >= 4 and not opponent.is_empty()):
		return false
	server.receive_host_packet({type = "launch_battle"})
	if not _poll_until(host, client, func(): return messages.back().type == "launch_battle"):
		return false
	var ready := {
		type = "readiness", game_id = state.game_id, instance_id = state.instance_id,
		turn = state.turn, ready_groups = [group.name]
	}
	var local_launch := {type = "launch_battle", state = host_state.merged({ready_groups = [group.name]}, true)}
	var remote_launch := {type = "launch_battle", state = state.merged({ready_groups = [group.name]}, true)}
	if opponent != [ready, local_launch if remote else remote_launch] or personal.map(func(m): return m.type) != [
			"submission_accepted", "readiness", "submission_accepted", "submission_rejected", "launch_battle"
		] or personal[1] != ready or personal.back() != (remote_launch if remote else local_launch):
		tests._fail("Only the submitting player should receive replies. Opponents see readiness alone")
		return false
	MultiplayerState.is_multiplayer = true
	MultiplayerState.pending_battle_state = messages.back().state
	MultiplayerState.my_group = "zerg"
	var battle := preload("res://src/battle/battle.tscn").instantiate()
	tests.add_child(battle)
	var ui = battle.get_node("turn_ui")
	var ok: bool = ui.llm_status_label.text == "Ready · " + group.name and ui.execute_button.text.contains("Waiting") == remote
	if not remote:
		EventBus.action_key_selected.emit("reload")
		var unit: Unit = battle.units.get_active_units()[0]
		var draft := unit.planned_action
		unit.set_meta("unit_id", -1)
		messages.clear()
		ui.execute_button.pressed.emit()
		ok = ok and _poll_until(host, client, func(): return not messages.is_empty())
		ok = ok and messages.front().type == "submission_rejected" and unit.planned_action == draft \
			and ui.llm_status_label.text.contains(messages.front().message) and ui.llm_status_label.text.contains("Ready · terran")
	battle.free()
	MultiplayerState.clear()
	if not ok:
		tests._fail("Opening a battle while waiting should show who is ready and respect the local lock")
	messages.clear()
	server.receive_host_packet({type = "restart", game_id = state.game_id, instance_id = state.instance_id})
	return _poll_until(host, client, func(): return not messages.is_empty()) and ok


static func _test_remote_submission(tests: Node) -> bool:
	var root := Node.new()
	tests.add_child(root)
	var host := SceneMultiplayer.new()
	tests.get_tree().set_multiplayer(host, root.get_path())
	var server := preload("res://src/server/game_server.gd").new()
	server.name = "GameServer"
	root.add_child(server)
	server.start_server(null, 0, "127.0.0.1")
	var host_messages := []
	server.host_message_received.connect(host_messages.append)
	var client := GameServer.multiplayer
	var original := client.multiplayer_peer
	var peer := ENetMultiplayerPeer.new()
	var messages := []
	var capture := func(m): messages.append(m)
	GameServer.server_message_received.connect(capture)
	var ok: bool = peer.create_client("127.0.0.1", host.multiplayer_peer.host.get_local_port()) == OK
	if ok:
		client.multiplayer_peer = peer
		ok = _poll_until(host, client, func(): return server.get_connected_players().size() == 2)
	if ok:
		server.receive_host_packet({type = "create_game", scenario_id = "eval_phase_fastmove_contact_zergling_vs_scout_hp1"})
		ok = _poll_until(host, client, func(): return messages.size() == 2)
	for remote in [false, true]:
		for move in [false, true]:
			if ok:
				ok = _waiting_messages(tests, server, host, client, messages, host_messages, remote, move)
	if ok:
		var state: Dictionary = messages.back().state
		MultiplayerState.is_multiplayer = true
		MultiplayerState.pending_battle_state = state
		MultiplayerState.my_group = "zerg"
		var battle := preload("res://src/battle/battle.tscn").instantiate()
		tests.add_child(battle)
		var ui = battle.get_node("turn_ui")
		var units: UnitsContainer = battle.units
		EventBus.action_key_selected.emit("reload")
		var unit := units.get_active_units()[0]
		var draft := unit.planned_action
		EventBus.replay_history_changed.emit([1], 1)
		EventBus.replay_available_changed.emit(true)
		ok = ok and not ui.replay_button.disabled
		messages.clear()
		# The draft mistakenly refers to the opposing Scout.
		unit.set_meta("unit_id", state.groups[0].units[0].unit_id)
		ui.execute_button.pressed.emit()
		ok = _poll_until(host, client, func(): return not messages.is_empty())
		ok = ok and messages.front().type == "submission_rejected" and units.can_execute_turn() \
			and not ui.execute_button.disabled and not ui.replay_button.disabled and unit.planned_action == draft
		var rejection: Dictionary = messages.front()
		messages.clear()
		unit.set_meta("unit_id", state.groups[1].units[0].unit_id)
		ui.execute_button.pressed.emit()
		GameServer.client_receive_message(rejection)
		messages.clear()
		EventBus.execute_turn_requested.emit()
		EventBus.unit_pick_requested.emit(unit)
		ok = ok and draft != null and not units.can_execute_turn() and ui.execute_button.disabled and ui.replay_button.disabled and ui.execute_button.text == "Submitting…"
		_poll_until(host, client, func(): return messages.size() >= 2)
		ok = ok and messages.map(func(m): return m.type) == ["submission_accepted", "readiness"] \
			and ui.replay_button.disabled and ui.execute_button.text.contains("Waiting") and unit.planned_action == draft \
			and ui.llm_status_label.text == "Ready · zerg"
		battle.free()
		MultiplayerState.clear()
		messages.clear()
		var host_order := {
			type = "submit_actions", game_id = state.game_id, instance_id = state.instance_id,
			turn = state.turn, group = "terran", player_id = 1,
			actions = [{unit_id = state.groups[0].units[0].unit_id, action_key = "rest_no_energy", path = [], end_point = [0, 0]}]
		}
		server.receive_host_packet(host_order)
		server.receive_host_packet(host_order)
		var retry := host_order.merged({
			group = "zerg", player_id = 2,
			actions = [{unit_id = state.groups[1].units[0].unit_id, action_key = "reload", path = [], end_point = [1, 0]}]
		}, true)
		GameServer.server_receive_packet.rpc_id(1, retry)
		GameServer.server_receive_packet.rpc_id(1, retry.merged({player_id = 1}, true))
		_poll_until(host, client, func(): return messages.size() >= 4)
		ok = ok and messages.map(func(m): return m.type) == ["readiness", "game_state", "submission_accepted", "submission_rejected"] \
			and messages[1].state.turn == 2 and messages[2].turn == 1 and messages[1].state.ready_groups.is_empty()
		for pair in [[messages, "zerg"], [host_messages, "terran"]]:
			var packets: Array = pair[0].filter(func(m): return m.has("turn_result"))
			var payload: Dictionary = JSON.parse_string(JSON.stringify(packets.back().turn_result))
			var view := PlayerTurnView.from_dict(payload)
			if view.get("observer_group") != pair[1] or view.resolved_turn != 1 or view.final_state.turn != 2 \
					or view.final_state.groups[0].units[0].unit_id != state.groups[0].units[0].unit_id \
					or view.has("orders") or view.outcome.status != "playing":
				tests._fail("Each seat needs its own authoritative turn after JSON transport")
				ok = false
			elif not await _watch_turn(tests, state, packets.back(), view):
				ok = false
		var resolved: Dictionary = messages[1]
		for loss in ["missing snapshot", "missing result", "gap during playback"]:
			MultiplayerState.is_multiplayer = true
			MultiplayerState.pending_battle_state = state
			MultiplayerState.my_group = "zerg"
			var recovering := preload("res://src/battle/battle.tscn").instantiate()
			tests.add_child(recovering)
			var board: UnitsContainer = recovering.units
			messages.clear()
			if loss == "missing snapshot":
				GameServer.client_receive_message({type = "game_state", turn_result = resolved.turn_result})
			elif loss == "missing result":
				GameServer.client_receive_message({type = "readiness", game_id = state.game_id,
					instance_id = state.instance_id, turn = 2, ready_groups = ["terran"]})
			else:
				GameServer.client_receive_message(resolved)
				var gap := resolved.duplicate(true)
				gap.turn_result.resolved_turn = 3
				gap.state.turn = 4
				GameServer.client_receive_message(gap)
			var locked: bool = not board.can_replay_turn() and recovering.get_node("turn_ui").llm_status_label.text.contains("Synchron")
			var answered := _poll_until(host, client, func(): return not messages.is_empty() and messages.back().type == "snapshot")
			if board.playback.is_playing():
				await board.playback.finished
			await tests.get_tree().process_frame
			if not locked or not answered or messages.back().state != resolved.state or board.turn_number != 2 \
					or not board.can_replay_turn() or not board.replay_turn_history.is_empty():
				tests._fail("Recover the private position without inventing history after %s" % loss)
				ok = false
			recovering.free()
			MultiplayerState.clear()
		host_messages.clear()
		peer.close()
		if not _poll_until(host, client, func(): return not host_messages.is_empty()) \
				or host_messages.back() != {type = "interrupted", game_id = state.game_id, instance_id = state.instance_id}:
			tests._fail("Notify the host when a seated peer disconnects")
			ok = false
	GameServer.server_message_received.disconnect(capture)
	client.multiplayer_peer = original
	peer.close()
	tests.get_tree().set_multiplayer(null, root.get_path())
	root.free()
	if not ok:
		tests._fail("Remote submit should freeze the draft before delivery, then wait. Got %s" % [messages.map(func(m): return m.type)])
		return false
	tests._pass("Remote board submits only once, even with delayed delivery")
	return true


static func _test_last_survivor(tests: Node) -> bool:
	var scenario := Scenarios.get_scenario_by_id("eval_phase_fastmove_contact_zergling_vs_scout_hp1")
	scenario.id = "server_last_survivor"
	scenario.groups[1].units = []
	scenario.groups.append({"name": "third", "units": []})
	Scenarios.available_scenarios.append(scenario)
	var server := preload("res://src/server/game_server.gd").new()
	server.register_host_player()
	var messages := []
	server.host_message_received.connect(messages.append)
	server.receive_host_packet({type = "create_game", scenario_id = scenario.id})
	var state: Dictionary = messages.back().state
	var order := {
		type = "submit_actions", game_id = state.game_id, instance_id = state.instance_id,
		turn = state.turn, group = "terran", player_id = 1,
		actions = [{unit_id = state.groups[0].units[0].unit_id, action_key = "move_short", path = [[0, 1]], end_point = [0, 1]}]
	}
	server.receive_host_packet(order)
	var result := PlayerTurnView.from_dict(messages.back().get("turn_result", {}))
	var terminal: bool = messages.back().state.phase == "terminal"
	var packet: Dictionary = messages.back()
	server.receive_host_packet(order.merged({turn = 2}, true))
	terminal = terminal and messages.back().type == "submission_rejected"
	server.receive_host_packet({type = "restart", game_id = state.game_id, instance_id = state.instance_id})
	var restart: Dictionary = messages.back()
	for host in [true, false]:
		MultiplayerState.is_multiplayer = true
		MultiplayerState.is_host = host
		MultiplayerState.my_group = "terran"
		MultiplayerState.pending_battle_state = state
		var battle := preload("res://src/battle/battle.tscn").instantiate()
		tests.add_child(battle)
		var board: UnitsContainer = battle.units
		var ui = battle.get_node("turn_ui")
		var incoming := GameServer.host_message_received if host else GameServer.server_message_received
		incoming.emit(packet)
		incoming.emit(packet)
		var ok: bool = board.playback.is_playing() and not ui.llm_status_label.text.contains("wins")
		if host:
			board.playback.skip()
		var deadline := tests.get_tree().create_timer(3.0)
		while board.playback.is_playing() and deadline.time_left > 0:
			await tests.get_tree().process_frame
		ok = ok and ui.llm_status_label.text == "Terran wins" and not ui.replay_button.disabled \
			and board.replay_turn_history.size() == 1 and not board.can_execute_turn()
		if ok:
			ui.replay_button.pressed.emit()
			ok = board.replaying
			board.playback.skip()
			await EventBus.replay_finished
			ok = ok and board.can_replay_turn() and not board.can_execute_turn() and ui.llm_status_label.text == "Terran wins"
		if ok:
			ui.replay_button.pressed.emit()
			incoming.emit(restart)
			await EventBus.replay_finished
			await tests.get_tree().process_frame
			incoming.emit(packet)
			ok = MultiplayerState.pending_battle_state.instance_id == restart.state.instance_id \
				and board.replay_turn_history.is_empty() and board.battle_phase == BattlePhase.Phase.PLANNING \
				and ui.llm_status_label.text.is_empty() and not board.playback.is_playing()
		if not ok:
			tests._fail("Show one verdict after the last playback and preserve it through post-game replay")
			terminal = false
		battle.free()
		MultiplayerState.clear()
	state = restart.state
	messages.clear()
	order.instance_id = state.instance_id
	# A non-wire extension invalidates the result after the Scout moved.
	order.actions[0].extra = Vector2.ZERO
	server.receive_host_packet(order)
	order.actions[0].erase("extra")
	server.receive_host_packet(order)
	server.receive_host_packet({type = "launch_battle"})
	server.free()
	Scenarios.available_scenarios.pop_back()
	if messages.map(func(m): return m.type) != [
			"submission_accepted", "readiness", "resolution_failed", "submission_rejected", "launch_battle"
		] or messages.back().state.turn != 1 or messages.back().state.groups != state.groups:
		tests._fail("Failed resolution must preserve the last position and lock orders without publishing a result")
		return false
	if result.get("outcome", {}).get("winner") != "terran" or not terminal:
		tests._fail("Server must close a three-seat match with one survivor")
		return false
	return true


static func _watch_turn(tests: Node, state: Dictionary, packet: Dictionary, view: Dictionary) -> bool:
	MultiplayerState.is_multiplayer = true
	MultiplayerState.is_host = view.observer_group == "terran"
	MultiplayerState.my_group = view.observer_group
	MultiplayerState.pending_battle_state = state
	var battle := preload("res://src/battle/battle.tscn").instantiate()
	tests.add_child(battle)
	var board: UnitsContainer = battle.units
	var observed := []
	board.playback.phase_finished.connect(func(_index, phase): observed.append(phase))
	var delivered := packet.duplicate(true)
	delivered.turn_result = JSON.parse_string(JSON.stringify(packet.turn_result))
	if MultiplayerState.is_host:
		GameServer.host_message_received.emit(delivered)
	else:
		GameServer.client_receive_message(delivered)
	var deadline := tests.get_tree().create_timer(3.0)
	while board.turn_number == 1 and deadline.time_left > 0:
		await tests.get_tree().process_frame
	var ok: bool = board.turn_number == 2 and observed == view.phases.filter(func(phase): return not phase.actions.is_empty())
	for side in view.final_state.groups:
		for spec in side.units:
			var unit: Unit = board.get_node(side.name).get_child(0)
			ok = ok and unit.get_meta("unit_id") == spec.unit_id and unit.health == spec.health and unit.energy == spec.energy
	if MultiplayerState.is_host:
		GameServer.host_message_received.emit(delivered)
	else:
		GameServer.client_receive_message(delivered)
	ok = ok and not board.playback.is_playing() and board.replay_turn_history.size() == 1
	EventBus.replay_turn_requested.emit(1)
	if MultiplayerState.is_host:
		GameServer.host_message_received.emit({type = "interrupted", game_id = state.game_id, instance_id = state.instance_id})
	else:
		GameServer.multiplayer.server_disconnected.emit()
	await tests.get_tree().process_frame
	await tests.get_tree().process_frame
	if board.can_replay_turn() or board.can_execute_turn() or board.playback.is_playing() \
			or not battle.get_node("turn_ui").llm_status_label.text.contains("disconnected"):
		tests._fail("Disconnect should interrupt replay and keep %s locked" % view.observer_group)
		ok = false
	battle.free()
	MultiplayerState.clear()
	if not ok:
		tests._fail("The %s board must present exactly its delivered phases and final stats" % view.observer_group)
	return ok
