extends RefCounted
## Tests for PureStateSimulator: immutable inputs and deterministic data-only turn resolution.

const PureStateSimulator = preload("res://src/simulation/pure_state_simulator.gd")


static func run_all(tests: Node) -> bool:
	var ok := true
	ok = _test_fast_contact(tests) and ok
	ok = _test_contact_json(tests) and ok
	ok = _test_invalid_result(tests) and ok
	ok = _test_simulate_turn_does_not_mutate_inputs(tests) and ok
	ok = _test_simulate_turn_returns_resolved_next_state(tests) and ok
	ok = _test_simulate_turn_is_deterministic(tests) and ok
	return ok


static func _make_attack_fixture() -> Dictionary:
	return {
		"game_state": {
			"groups": [
				{
					"name": "terran",
					"ai": false,
					"units": [
						{
							"unit_id": 1,
							"def_path": "res://src/unit/definitions/marine.tres",
							"cell": [1, 0],
							"health": 3,
							"max_health": 3,
							"energy": 4,
							"max_energy": 4,
						}
					],
				},
				{
					"name": "zerg",
					"ai": false,
					"units": [
						{
							"unit_id": 2,
							"def_path": "res://src/unit/definitions/zergling.tres",
							"cell": [0, 0],
							"health": 1,
							"max_health": 1,
							"energy": 0,
							"max_energy": 0,
						}
					],
				},
			]
		},
		"player_actions": {
			"terran": [
				{
					"unit_id": 1,
					"action_key": "attack_short",
					"path": [],
					"end_point": [0, 0],
				}
			],
			"zerg": [],
		},
	}


static func _test_simulate_turn_does_not_mutate_inputs(tests: Node) -> bool:
	tests._log("test_pure_state_simulator: simulate_turn does not mutate inputs")
	var fixture: Dictionary = _make_attack_fixture()
	var game_state: Dictionary = fixture.game_state
	var player_actions: Dictionary = fixture.player_actions
	var original_state: Dictionary = game_state.duplicate(true)
	var original_actions: Dictionary = player_actions.duplicate(true)

	PureStateSimulator.simulate_turn(game_state, player_actions)

	if game_state != original_state:
		tests._fail("simulate_turn should not mutate caller game_state")
		return false
	if player_actions != original_actions:
		tests._fail("simulate_turn should not mutate caller player_actions")
		return false
	tests._pass("simulate_turn does not mutate inputs")
	return true


static func _test_simulate_turn_returns_resolved_next_state(tests: Node) -> bool:
	tests._log("test_pure_state_simulator: simulate_turn returns resolved next state")
	var fixture: Dictionary = _make_attack_fixture()
	var result: Dictionary = PureStateSimulator.simulate_turn(fixture.game_state, fixture.player_actions)
	if not result.has("next_state") or not result.has("recording"):
		tests._fail("simulate_turn should return next_state and recording")
		return false
	var next_state: Dictionary = result.next_state
	var zerg_units: Array = next_state.get("groups", [])[1].get("units", [])
	if not zerg_units.is_empty():
		tests._fail("resolved next_state should remove eliminated zergling")
		return false
	var died_ids: Array = result.recording.get("died_ids", [])
	if 2 not in died_ids:
		tests._fail("recording should include eliminated zergling id")
		return false
	tests._pass("simulate_turn returns resolved next state")
	return true


static func _test_simulate_turn_is_deterministic(tests: Node) -> bool:
	tests._log("test_pure_state_simulator: identical inputs produce identical outputs")
	var fixture: Dictionary = _make_attack_fixture()
	var result_a: Dictionary = PureStateSimulator.simulate_turn(fixture.game_state, fixture.player_actions)
	var result_b: Dictionary = PureStateSimulator.simulate_turn(fixture.game_state, fixture.player_actions)
	if result_a != result_b:
		tests._fail("identical pure-state simulations should produce identical results")
		return false
	tests._pass("identical inputs produce identical outputs")
	return true


static func _contact_result():
	var zergling := "res://src/unit/definitions/zergling.tres"
	var state := {
		"command_hexes": {"red": [-4, 0], "blue": [4, 0]},
		"groups": [
			{"name": "red", "units": [
				{"unit_id": 11, "cell": [0, 0], "health": 2, "def_path": zergling},
				{"unit_id": 12, "cell": [-2, 0], "health": 2, "def_path": zergling},
			]},
			{"name": "blue", "units": [{"unit_id": 23, "cell": [1, 0], "health": 1}]},
		],
	}
	var orders := {
		"red": [{"unit_id": 11, "action_key": "fast_move", "path": [[0, 0]], "end_point": [1, 0]}],
		"blue": [{"unit_id": 23, "action_key": "move_short", "path": [[1, 0]], "end_point": [2, 0]}],
	}
	return PureStateSimulator.resolve_turn(state, orders, "game", "first", 6)


static func _test_fast_contact(tests: Node) -> bool:
	var result = _contact_result()
	var names := []
	for phase in result.phases:
		names.append(phase.name)
	if names != ["fast move", "fast ability", "move", "ability", "slow move", "slow ability", "spawn", "end of turn"]:
		tests._fail("contact turn should retain all checkpoints")
		return false
	var move: Dictionary = result.phases[0].actions[0]
	var contact: Dictionary = result.phases[1]
	if move.actor_id != 11 or move.origin != [0, 0] or move.path != [[0, 0], [1, 0]] or move.destination != [1, 0]:
		tests._fail("fast movement should preserve the resolved path")
		return false
	if contact.actions.size() != 1 or contact.hits.size() != 1:
		tests._fail("only the zergling in contact should trigger")
		return false
	var attack: Dictionary = contact.actions[0]
	var hit: Dictionary = contact.hits[0]
	if attack.actor_id != 11 or attack.origin != [1, 0] or attack.action_key != "attack_passive" or not attack.passive \
			or hit.action_id != attack.action_id or hit.source_id != 11 or hit.target_id != 23 or hit.cell != [1, 0] or hit.amount != 1:
		tests._fail("contact hit must link the resolved origin to the victim")
		return false
	var change: Dictionary = contact.unit_changes[23]
	if change.before.health != 1 or change.after.health != 0 or not change.removed \
			or not result.final_state.groups[1].units.is_empty() or result.outcome.winner != "red":
		tests._fail("contact should eliminate the victim before its normal move")
		return false
	tests._pass("fast contact recorded before normal movement")
	return true


static func _test_contact_json(tests: Node) -> bool:
	var result: TurnResult = _contact_result()
	result.starting_state["metadata"] = {23: 9223372036854775806, "23": "side"}
	var wire: Dictionary = JSON.parse_string(JSON.stringify(result.to_dict()))
	var restored := TurnResult.from_dict(wire)
	if restored == null or restored.match_id != "game" or restored.instance_id != "first" or restored.resolved_turn != 6 \
			or restored.starting_state != result.starting_state or restored.orders != result.orders \
			or restored.phases != result.phases or restored.final_state != result.final_state \
			or restored.capture != result.capture or restored.outcome != result.outcome:
		tests._fail("contact result must survive JSON without losing orders or numeric keys")
		return false
	if not (restored.phases[1].hits[0].target_id is int) or not restored.phases[1].unit_changes.has(23) \
			or restored.orders.red[0].has("_summary_submission_id") or restored.starting_state.groups[0].units[0].cell != [0, 0]:
		tests._fail("contact should preserve numeric identities and unmodified orders and opening")
		return false
	tests._pass("contact result round trip")
	return true


static func _test_invalid_result(tests: Node) -> bool:
	var result: TurnResult = _contact_result()
	var wrong_version := result.to_dict()
	wrong_version.version = 99
	var missing_state := result.to_dict()
	missing_state.erase("final_state")
	var missing_target := result.to_dict()
	missing_target.phases[1].hits[0].erase("target_id")
	var wrong_phase := result.to_dict()
	wrong_phase.phases.reverse()
	var scene := result.to_dict()
	scene.orders.red[0]["node"] = tests
	for invalid in [wrong_version, missing_state, missing_target, wrong_phase, scene]:
		if TurnResult.from_dict(invalid) != null:
			tests._fail("invalid turn result accepted")
			return false
	result.starting_state["node"] = tests
	if not result.to_dict().is_empty():
		tests._fail("scene references should never be serialized")
		return false
	tests._pass("invalid turn results rejected")
	return true
