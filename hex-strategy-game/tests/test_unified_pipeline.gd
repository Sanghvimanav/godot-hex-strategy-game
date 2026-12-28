extends RefCounted
## Tests that SP and MP share the same rule source: TurnExecutionCore and TurnExecutor
## use consistent damage logic (get_damage_cells matches get_damage_cells_for_config).

const TurnExecutionCore = preload("res://src/battle/turn_execution_core.gd")
const TurnExecutor = preload("res://src/battle/turn_executor.gd")
const ActionInstance = preload("res://src/unit/action_collection.gd")

static func run_all(tests: Node) -> bool:
	var ok := true
	ok = _test_damage_cells_self_matches(tests) and ok
	ok = _test_damage_cells_ray_matches(tests) and ok
	ok = _test_damage_cells_target_matches(tests) and ok
	ok = _test_execute_turn_recording_structure(tests) and ok
	ok = _test_commit(tests) and ok
	ok = _test_rollback(tests) and ok
	ok = _test_terminal(tests) and ok
	return ok

static func _test_damage_cells_self_matches(tests: Node) -> bool:
	tests._log("test_unified_pipeline: TurnExecutor.get_damage_cells matches core for self")
	var ac := ActionInstance.new(null, null)
	ac.path = []
	ac.end_point = Vector2(0, 0)
	var config := { "pattern": "self" }
	var attacker_cell := Vector2(3, -1)
	var core_cells := TurnExecutionCore.get_damage_cells_for_config(3, -1, [], [0, 0], config)
	var exec_cells := TurnExecutor.get_damage_cells(attacker_cell, ac, config)
	if core_cells.size() != exec_cells.size():
		tests._fail("self: core and executor should return same count, core=%d exec=%d" % [core_cells.size(), exec_cells.size()])
		return false
	for i in core_cells.size():
		if not HexGrid.cell_equal(core_cells[i], exec_cells[i]):
			tests._fail("self: cell %d should match" % i)
			return false
	tests._pass("TurnExecutor.get_damage_cells matches core for self")
	return true

static func _test_damage_cells_ray_matches(tests: Node) -> bool:
	tests._log("test_unified_pipeline: TurnExecutor.get_damage_cells matches core for ray")
	var ac := ActionInstance.new(null, null)
	ac.path = [Vector2(1, 0)]
	ac.end_point = Vector2(2, 0)
	var config := { "pattern": "ray" }
	var core_cells := TurnExecutionCore.get_damage_cells_for_config(0, 0, ac.path, ac.end_point, config)
	var exec_cells := TurnExecutor.get_damage_cells(Vector2(0, 0), ac, config)
	if core_cells.size() != exec_cells.size():
		tests._fail("ray: core and executor should return same count, core=%d exec=%d" % [core_cells.size(), exec_cells.size()])
		return false
	for i in core_cells.size():
		if not HexGrid.cell_equal(core_cells[i], exec_cells[i]):
			tests._fail("ray: cell %d should match" % i)
			return false
	tests._pass("TurnExecutor.get_damage_cells matches core for ray")
	return true

static func _test_damage_cells_target_matches(tests: Node) -> bool:
	tests._log("test_unified_pipeline: TurnExecutor.get_damage_cells matches core for target")
	var ac := ActionInstance.new(null, null)
	ac.path = [Vector2(1, 0)]
	ac.end_point = Vector2(2, 0)
	var config := { "pattern": "target" }
	var core_cells := TurnExecutionCore.get_damage_cells_for_config(0, 0, ac.path, ac.end_point, config)
	var exec_cells := TurnExecutor.get_damage_cells(Vector2(0, 0), ac, config)
	if core_cells.size() != exec_cells.size():
		tests._fail("target: core and executor should return same count")
		return false
	for i in core_cells.size():
		if not HexGrid.cell_equal(core_cells[i], exec_cells[i]):
			tests._fail("target: cell %d should match" % i)
			return false
	tests._pass("TurnExecutor.get_damage_cells matches core for target")
	return true

static func _test_execute_turn_recording_structure(tests: Node) -> bool:
	tests._log("test_unified_pipeline: execute_turn produces valid recording structure")
	var game_state := {
		"groups": [
			{ "name": "terran", "ai": false, "units": [
				{ "unit_id": 1, "def_path": "res://src/unit/definitions/zergling.tres", "cell": [0, 0], "health": 1, "max_health": 1, "energy": 0, "max_energy": 0 }
			]},
			{ "name": "zerg", "ai": false, "units": [
				{ "unit_id": 2, "def_path": "res://src/unit/definitions/marine.tres", "cell": [1, 0], "health": 2, "max_health": 3, "energy": 0, "max_energy": 0 }
			]}
		]
	}
	var player_actions := {
		"terran": [
			{ "unit_id": 1, "action_key": "fast_move", "path": [[1, 0]], "end_point": [1, 0] }
		],
		"zerg": []
	}
	var recording := TurnExecutionCore.execute_turn(game_state, player_actions)
	if not recording.has("actions"):
		tests._fail("recording should have actions")
		return false
	if not recording.has("died_ids"):
		tests._fail("recording should have died_ids")
		return false
	var has_move := false
	var has_ability := false
	for a in recording.actions:
		if a.get("type", "") == "move":
			has_move = true
		elif str(a.get("type", "")) in ["fast ability", "ability", "slow ability"]:
			has_ability = true
	if not has_move:
		tests._fail("recording should have move action")
		return false
	if not has_ability:
		tests._fail("recording should have ability action (passive)")
		return false
	tests._pass("execute_turn produces valid recording structure")
	return true


static func _match_position() -> Dictionary:
	return MatchOpening.new({"groups": [
		{"name": "red", "units": [{"def_path": "res://src/unit/definitions/marine.tres",
			"health": 1, "max_health": 4, "cell": [0, 0],
			"effects": [{"kind": "HealOverTime", "params": {"heal_per_turn": 1}, "duration": 2}]}]},
		{"name": "blue", "units": [{"def_path": "res://src/unit/definitions/zergling.tres", "cell": [4, 0]}]},
	]}).state()


static func _test_commit(tests: Node) -> bool:
	var session := MatchSession.new(_match_position(), "local", "first")
	var orders := {"blue": [{"unit_id": 2, "action_key": "fast_move", "path": [[3, 0]], "end_point": [3, 0]}], "red": []}
	var first := session.submit(orders, {"score": 7})
	if first == null or first.final_state.groups[0].units[0].health != 2:
		tests._fail("First turn should tick healing once")
		return false
	# Simulate a broken presentation mutating every provided copy.
	first.final_state.groups.clear()
	first.orders.clear()
	orders.blue.clear()
	var second := session.submit(orders)
	var history := session.history()
	if second == null or second.resolved_turn != 2 or second.starting_state.groups[1].units[0].cell != [3, 0] \
			or second.final_state.groups[0].units[0].health != 3 or session.state().turn != 3 \
			or history.size() != 2 or history[0].orders.blue.size() != 1 or history[0].diagnostics != {"score": 7}:
		tests._fail("Planning and history must survive presentation failure and preserve the submitted orders")
		return false
	tests._pass("Consecutive commitments preserve state and exact orders independently of presentation")
	return true


static func _test_rollback(tests: Node) -> bool:
	var session := MatchSession.new(_match_position(), "local", "first")
	session.submit({"red": [], "blue": []})
	var before := session.state()
	var history := session.history()
	# The move resolves, but the result cannot be stored with this non-wire value.
	var move := {"unit_id": 2, "action_key": "fast_move", "path": [[3, 0]], "end_point": [3, 0], "extra": Vector2.ZERO}
	var orders := {"blue": [move], "red": []}
	if session.submit(orders) != null or session.state() != before or session.history() != history:
		tests._fail("An invalid result must discard movement, healing and history together")
		return false
	var accepted := orders.duplicate(true)
	orders.blue.clear()
	if session.error.is_empty() or session.submit(orders) != null or session.accepted_orders() != accepted:
		tests._fail("A failed commitment must keep the accepted orders locked")
		return false
	tests._pass("Failed results preserve the previous turn and lock accepted orders")
	return true


static func _test_terminal(tests: Node) -> bool:
	var position := _match_position()
	var orders := {"red": [], "blue": []}
	var capped := MatchSession.new(position, "local", "first", 1)
	var limit := capped.submit(orders)
	if limit.outcome.get("status") != "turn_limit" or limit.outcome.draw or limit.final_state.turn != 1 \
			or capped.submit(orders) != null:
		tests._fail("A turn cap closes submissions without a draw or another planning turn")
		return false
	position.groups[1].units.clear()
	var won := MatchSession.new(position, "local", "second", 1)
	var victory := won.submit(orders)
	if victory.outcome.winner != "red" or victory.outcome.status != "terminal" or not won.closed:
		tests._fail("Elimination on the last turn takes precedence over the cap")
		return false
	tests._pass("Terminal and unresolved commitments close submissions immediately")
	return true
