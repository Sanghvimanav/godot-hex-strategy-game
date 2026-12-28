extends RefCounted
## Tests for PureStateSimulator: immutable inputs and deterministic data-only turn resolution.

const PureStateSimulator = preload("res://src/simulation/pure_state_simulator.gd")


static func run_all(tests: Node) -> bool:
	var ok := true
	ok = _test_spawn_order(tests) and ok
	ok = _test_planning_turn(tests) and ok
	ok = _test_reconstruction(tests) and ok
	ok = _test_effects(tests) and ok
	ok = _test_economy(tests) and ok
	ok = _test_spawn_cost(tests) and ok
	ok = _test_cancel_after_contact(tests) and ok
	ok = _test_miss_and_overheal(tests) and ok
	ok = _test_last_heal(tests) and ok
	ok = _test_overkill(tests) and ok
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
	var missing_reason := result.to_dict()
	missing_reason.phases[2].cancellations[0].erase("reason")
	var missing_damage := result.to_dict()
	missing_damage.phases[1].totals["@23"].erase("damage")
	var wrong_phase := result.to_dict()
	wrong_phase.phases.reverse()
	var scene := result.to_dict()
	scene.orders.red[0]["node"] = tests
	for invalid in [wrong_version, missing_state, missing_target, missing_damage, missing_reason, wrong_phase, scene]:
		if TurnResult.from_dict(invalid) != null:
			tests._fail("invalid turn result accepted")
			return false
	result.starting_state["node"] = tests
	if not result.to_dict().is_empty():
		tests._fail("scene references should never be serialized")
		return false
	tests._pass("invalid turn results rejected")
	return true


static func _test_overkill(tests: Node) -> bool:
	var state := {"groups": [
		{"name": "a", "units": [
			{"unit_id": 1, "cell": [-1, 0], "health": 1},
			{"unit_id": 2, "cell": [1, 0], "health": 1},
		]},
		{"name": "b", "units": [{"unit_id": 3, "cell": [0, 0], "health": 2}]},
	]}
	var orders := {"a": [{"unit_id": 1, "action_key": "explode"}, {"unit_id": 2, "action_key": "explode"}]}
	for iteration in 2:
		var result := PureStateSimulator.resolve_turn(state, orders, "battle", "one", 1)
		var phase: Dictionary = result.phases[5]
		var sources := []
		for hit in phase.hits:
			if hit.target_id == 3 and hit.amount == 2 and hit.cell == [0, 0] and hit.kind == "damage" \
					and phase.actions[hit.action_id].actor_id == hit.source_id:
				sources.append(hit.source_id)
		sources.sort()
		var change: Dictionary = phase.unit_changes[3]
		if sources != [1, 2] or phase.totals[3].damage != 4 or change.before.health != 2 \
				or change.after.health != 0 or not change.removed or not result.final_state.groups[1].units.is_empty():
			tests._fail("both explosions should deal 2 with only 2 HP lost in total")
			return false
		var restored := TurnResult.from_dict(JSON.parse_string(JSON.stringify(result.to_dict())))
		if restored == null or restored.phases != result.phases or restored.orders != orders:
			tests._fail("overkill contributions and exact submissions must survive JSON in either order")
			return false
		orders.a.reverse()
	tests._pass("overkill preserves both hits regardless of order")
	return true


static func _test_last_heal(tests: Node) -> bool:
	var state := {"groups": [
		{"name": "a", "units": [
			{"unit_id": 1, "cell": [0, 0], "health": 1},
			{"unit_id": 2, "cell": [1, 0], "health": 1},
		]},
		{"name": "b", "units": [{"unit_id": 3, "cell": [0, 1], "health": 1}]},
	]}
	var orders := {
		"a": [{"unit_id": 1, "action_key": "heal_adjacent", "end_point": [1, 0]},
			{"unit_id": 2, "action_key": "attack_short", "end_point": [0, 1]}],
		"b": [{"unit_id": 3, "action_key": "attack_area_adjacent"}],
	}
	var result := PureStateSimulator.resolve_turn(state, orders, "battle", "one", 1)
	var phase: Dictionary = result.phases[3]
	var survivor: Dictionary = phase.unit_changes[2]
	if phase.hits.size() != 4 or phase.totals[2] != {"damage": 1, "healing": 1} \
			or survivor.before.health != 1 or survivor.after.health != 1 or survivor.removed \
			or not phase.unit_changes[1].removed or not phase.unit_changes[3].removed:
		tests._fail("a dying healer should save its ally as the ally kills the attacker")
		return false
	for hit in phase.hits:
		if hit.kind == "heal" and hit.source_id == 1 and hit.target_id == 2 and hit.amount == 1 \
				and phase.actions[hit.action_id].submission_id == 1 and result.final_state.groups[0].units[0].health == 1:
			tests._pass("simultaneous healing offsets lethal damage during mutual kills")
			return true
	tests._fail("missing contribution from eliminated healer")
	return false


static func _test_miss_and_overheal(tests: Node) -> bool:
	var state := {"groups": [
		{"name": "a", "units": [
			{"unit_id": 1, "cell": [0, 0], "health": 2},
			{"unit_id": 2, "cell": [1, 0], "health": 2, "max_health": 2},
		]},
		{"name": "b", "units": [{"unit_id": 3, "cell": [0, 1], "health": 1}]},
	]}
	var orders := {
		"a": [{"unit_id": 1, "action_key": "heal_adjacent", "end_point": [1, 0]}],
		"b": [{"unit_id": 3, "action_key": "attack_ray", "end_point": [1, 1]}],
	}
	var result := PureStateSimulator.resolve_turn(state, orders, "battle", "one", 1)
	var phase: Dictionary = result.phases[3]
	var change: Dictionary = phase.unit_changes[2]
	if phase.actions.size() != 2 or phase.actions[0].get("reason") != "miss" \
			or phase.actions[0].cells != [[1, 1]] or phase.actions[1].get("reason") != "ineffective_heal" \
			or phase.hits.size() != 1 or phase.totals[2].healing != 1 \
			or change.before.health != 2 or change.after.health != 2:
		tests._fail("misses and clamped heals should be distinct executed actions")
		return false
	tests._pass("miss and ineffective heal retain their target cells and raw healing")
	return true


static func _test_cancel_after_contact(tests: Node) -> bool:
	var result: TurnResult = _contact_result()
	var phase: Dictionary = result.phases[2]
	if phase.get("cancellations", []).size() != 1 or not phase.actions.is_empty() \
			or result.orders.blue != [{"unit_id": 23, "action_key": "move_short", "path": [[1, 0]], "end_point": [2, 0]}]:
		tests._fail("the later order should remain submitted but be cancelled before normal movement")
		return false
	var cancelled: Dictionary = phase.cancellations[0]
	if cancelled.actor_id != 23 or cancelled.submission_id != 2 or cancelled.action_key != "move_short" \
			or cancelled.reason != "eliminated_before_phase" or cancelled.cause_phase != "fast ability":
		tests._fail("cancellation must link the order to the phase where the actor died")
		return false
	tests._pass("contact elimination cancels the later order without erasing it")
	return true


static func _resolved(state: Dictionary, orders: Dictionary, turn := 1) -> TurnResult:
	var result := PureStateSimulator.resolve_turn(state, orders, "battle", "one", turn)
	return TurnResult.from_dict(JSON.parse_string(JSON.stringify(result.to_dict())))


static func _test_spawn_cost(tests: Node) -> bool:
	var parent := {"unit_id": 7, "cell": [2, 0], "health": 3, "max_health": 6}
	var state := {"groups": [{"name": "a", "units": [parent], "resources": {"people": 5}}]}
	var result := _resolved(state, {"a": [{"unit_id": 7, "action_key": "spawn_fester_zergling"}]})
	var spawn := result.phases[6]
	if spawn.actions.size() != 1 or spawn.actions[0].spawned_unit_id != 8 or spawn.hits.size() != 1 \
			or spawn.hits[0].kind != "self_damage" or spawn.hits[0].amount != 3 \
			or spawn.unit_changes[7].before != parent or not spawn.unit_changes[7].removed \
			or spawn.unit_changes[7].after.health != 0 or not spawn.unit_changes[8].created \
			or spawn.unit_changes[8].group != "a" or spawn.unit_changes[8].after.cell != [2, 0] \
			or spawn.group_changes.a.before.people != 5 or spawn.group_changes.a.after.people != 2:
		tests._fail("spawn should link the new unit to the parent's lethal cost and inventory")
		return false
	var rebuilt := {"name": "a", "units": [spawn.unit_changes[8].after], "resources": spawn.group_changes.a.after}
	if result.final_state.groups != [rebuilt]:
		tests._fail("spawn changes must reconstruct the entire surviving group")
		return false
	tests._pass("spawn creation and lethal cost")
	return true


static func _test_economy(tests: Node) -> bool:
	var key := HexGrid.get_cell_key(0, 0)
	var state := {"groups": [{"name": "a", "units": [
		{"unit_id": 1, "cell": [0, 0], "health": 4, "max_health": 6},
		{"unit_id": 2, "cell": [1, 0], "health": 2, "energy": 2, "max_energy": 3},
		{"unit_id": 3, "cell": [4, 0], "health": 2},
	]}], "tile_resources": {key: {"resource_type": "people", "amount": 5}}}
	var result := _resolved(state, {"a": [
		{"unit_id": 1, "action_key": "consume"},
		{"unit_id": 2, "action_key": "attack_long", "end_point": [3, 0]},
		{"unit_id": 2, "action_key": "reload"},
		{"unit_id": 3, "action_key": "explode"},
	]})
	var early := result.phases[3]
	var late := result.phases[5]
	if early.actions.size() != 2 or early.tile_changes[key].before.amount != 5 or early.tile_changes[key].after.amount != 3 \
			or early.group_changes.a.after != {"people": 1} or early.hits[0].kind != "heal" \
			or early.unit_changes[1].after.health != 5 or early.unit_changes[2].before.energy != 2 \
			or early.unit_changes[2].after.energy != 0 or late.unit_changes[2].before.energy != 0 \
			or late.unit_changes[2].after.energy != 1 or late.unit_changes[2].after.health != 2 \
			or late.actions.size() != 2 or late.hits[0].kind != "self_damage" or late.hits[0].amount != 999 \
			or not late.unit_changes[3].removed:
		tests._fail("consume, attack, reload and explosion must account for resources at each checkpoint")
		return false
	tests._pass("extraction, energy and self damage")
	return true


static func _test_effects(tests: Node) -> bool:
	var state := {"groups": [
		{"name": "a", "units": [{"unit_id": 1, "cell": [0, 0], "health": 2}]},
		{"name": "b", "units": [{"unit_id": 2, "cell": [2, 0], "health": 2, "max_health": 3,
			"effects": [{"kind": "HealOverTime", "duration": 2, "params": {"heal_per_turn": 1}}]}]},
	]}
	var first := _resolved(state, {"a": [{"unit_id": 1, "action_key": "attack_hydralisk", "end_point": [2, 0]}]})
	var attack := first.phases[3]
	var end := first.phases[7]
	if not attack.has("effects") or attack.effects.size() != 1 or attack.effects[0].event != "apply" \
			or not attack.unit_changes[2].after.effects[1].pending_first_tick \
			or end.effects.size() != 2 or end.effects[1].event != "activate" \
			or end.unit_changes[2].after.effects[1].pending_first_tick or end.hits.size() != 1 \
			or end.hits[0].effect_id != 0 or end.unit_changes[2].after.health != 2:
		tests._fail("stun application and deferred activation must remain distinct from healing")
		return false
	var second := _resolved(first.final_state, {"b": [{"unit_id": 2, "action_key": "move_short", "path": [[2, 0]], "end_point": [3, 0]}]})
	var expiry := second.phases[7]
	var target: Dictionary = second.final_state.groups[1].units[0]
	if target.cell != [2, 0] or target.health != 3 or target.effects != [] \
			or expiry.effects.size() != 4 or expiry.effects[0].event != "tick" or expiry.effects[1].event != "expire" \
			or expiry.effects[2].event != "tick" or expiry.effects[3].event != "expire" \
			or expiry.unit_changes[2].before.effects != end.unit_changes[2].after.effects \
			or expiry.unit_changes[2].after.effects != [] or expiry.totals[2].healing != 1:
		tests._fail("active stun blocks movement before both effects tick and expire once")
		return false
	tests._pass("effects across two turns")
	return true


static func _test_reconstruction(tests: Node) -> bool:
	var key := HexGrid.get_cell_key(0, 0)
	var opening := {
		"command_hexes": {"a": [-4, 0], "b": [4, 0]},
		"tile_resources": {key: {"resource_type": "people", "amount": 5}},
		"groups": [
			{"name": "a", "resources": {"people": 5}, "units": [
				{"unit_id": 1, "cell": [0, 0], "health": 4, "max_health": 6},
				{"unit_id": 2, "cell": [2, 0], "health": 3, "max_health": 6},
				{"unit_id": 3, "cell": [3, 0], "health": 1, "max_health": 3,
					"effects": [{"kind": "HealOverTime", "duration": 1, "params": {"heal_per_turn": 1}}]},
			]},
			{"name": "b", "units": [{"unit_id": 4, "cell": [-3, 0], "health": 2}]},
		],
	}
	var orders := {"a": [
		{"unit_id": 1, "action_key": "consume"},
		{"unit_id": 2, "action_key": "spawn_fester_zergling"},
		{"unit_id": 3, "action_key": "move_short", "path": [[3, 0]], "end_point": [4, 0]},
	], "b": []}
	var first := _resolved(opening, orders)
	var second := _resolved(first.final_state, {"a": [], "b": []}, 2)
	var before_tick: Dictionary = first.reconstruct(7)
	if before_tick.groups[0].units[1].health != 1 or before_tick.groups[0].units[1].cell != [4, 0] \
			or before_tick.groups[0].units[2].unit_id != 1_000_001 or before_tick.groups[0].resources.people != 3:
		tests._fail("spawn checkpoint must include movement, inventory and replacement before healing")
		return false
	if first.final_state.groups[0].units[1].health != 2 or first.capture.occupants.a != [3] \
			or second.outcome.termination_reason != "command_hex_capture":
		tests._fail("expected healing on arrival followed by command capture on the next turn")
		return false
	var turns := []
	for result: TurnResult in [first, second]:
		var simulation := PureStateSimulator.simulate_turn(result.starting_state, result.orders)
		if simulation.next_state != result.final_state or simulation.capture != result.capture or simulation.outcome != result.outcome:
			tests._fail("recording changed the resolved position or verdict")
			return false
		var expected := result.final_state
		result.final_state = {}
		if result.reconstruct(8) != expected or result.reconstruct(0) != result.starting_state:
			tests._fail("the opening and ordered changes must reproduce the complete position")
			return false
		turns.append({"turn": result.resolved_turn, "submitted_actions": result.orders})
	var replay := PureStateReplayV1.build(opening, turns)
	if not PureStateReplayV1.verify(replay).verified or replay.turns[0].state_hash_after != PureStateHash.hash_state(second.starting_state) \
			or replay.turns[1].state_hash_after != PureStateHash.hash_state(second.reconstruct(8)):
		tests._fail("independently replayed orders must match both recorded boundaries")
		return false
	tests._pass("mixed turn reconstruction and independent replay")
	return true


static func _test_planning_turn(tests: Node) -> bool:
	var opening := {"turn": 6, "groups": [{"name": "a", "units": []}]}
	var result := PureStateSimulator.resolve_turn(opening, {"a": []}, "game", "one", 6)
	result.advance_turn()
	var restored := TurnResult.from_dict(JSON.parse_string(JSON.stringify(result.to_dict())))
	if restored.reconstruct(7).turn != 6 or restored.reconstruct(8).turn != 7 \
			or restored.final_state.turn != 7 or restored.resolved_turn != 6:
		tests._fail("only the final checkpoint should advance planning")
		return false
	tests._pass("recorded turn advancement")
	return true


static func _test_spawn_order(tests: Node) -> bool:
	var opening := {"groups": [{"name": "a", "resources": {"people": 8}, "units": [
		{"unit_id": 7, "cell": [2, 0], "health": 3},
		{"unit_id": 8, "cell": [1, 0], "health": 3},
	]}]}
	var result := _resolved(opening, {"a": [
		{"unit_id": 7, "action_key": "spawn_fester_zergling"},
		{"unit_id": 8, "action_key": "spawn_fester_zergling"},
	]})
	if result.final_state.groups[0].units.size() != 2 or result.reconstruct(8) != result.final_state:
		tests._fail("JSON key sorting must preserve spawn order across IDs 9 and 10")
		return false
	tests._pass("multiple spawns preserve roster order")
	return true
