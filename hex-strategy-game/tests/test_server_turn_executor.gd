extends RefCounted
## Tests for ServerTurnExecutor: validate_action, execute_turn delegation.

const ServerTurnExecutor = preload("res://src/server/server_turn_executor.gd")
const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")

static func run_all(tests: Node) -> bool:
	var ok := _test_restart_opening(tests)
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
	server.receive_host_packet({"type": "restart"})
	server.free()
	if states.size() != 2 or states[0].game_id != states[1].game_id \
		or states[0].get("instance_id", "") == states[1].get("instance_id", "") \
		or states[0].groups != states[1].groups or states[0].groups[0].player_id != 1 \
		or states[0].groups[1].units[0].health != 1:
		tests._fail("Restart must retain seats and scenario HP in a fresh instance of the same lobby")
		return false
	tests._pass("Server restarts with the configured opening in a new match instance")
	return true
