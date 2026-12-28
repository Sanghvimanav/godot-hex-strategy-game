extends RefCounted

const Dev = preload("res://tools/full_game_dev.gd")


static func run_all(tests: Node) -> bool:
	tests._log("Development full game: openings, economy and synthetic two-turn replay")
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var seen := {}
	for seed_id in range(1, 65):
		var state := Dev.opening(seed_id)
		var occupied := []
		for group in state.groups:
			for unit in group.units:
				if unit.cell in occupied or HexGrid.hex_distance(0, 0, unit.cell[0], unit.cell[1]) > state.hex_radius:
					tests._fail("Overlapping or off-board deployment")
					return false
				occupied.append(unit.cell)
		var digest := PureStateHash.hash_state(state)
		if seen.has(digest) or state.has("command_hexes") or state != Dev.opening(seed_id):
			tests._fail("Duplicate, unstable or command opening")
			return false
		seen[digest] = true
	if not Dev.opening(0).is_empty() or not Dev.opening(65).is_empty():
		tests._fail("Unknown opening IDs must not alias known seeds")
		return false
	if not _economy():
		tests._fail("Development resource or production mechanics failed")
		return false
	if not _elimination():
		tests._fail("Last-turn elimination must precede the safety cap")
		return false
	if not _sentinel_memory():
		tests._fail("Sentinel replay lost a hidden contact or retained a witnessed casualty")
		return false
	if not _sentinel_pair():
		tests._fail("Sentinel settings, timed search or replay failed")
		return false
	if not _pair():
		tests._fail("Development pair or replay failed")
		return false
	return true


static func _order(state: Dictionary, id: int, key: String) -> Dictionary:
	for action in PureStateLegalActions.get_legal_actions(state, id):
		if action.action_key == key:
			return action
	return {}


static func _economy() -> bool:
	var state := Dev.opening(1)
	var mined: Dictionary = PureStateSimulator.simulate_turn(state, {
		"terran": [_order(state, 4, "mine_crystal"), _order(state, 3, "recruit_people")],
		"zerg": [_order(state, 6, "consume")],
	}).next_state
	if mined.groups[0].resources != {"crystal": 1, "people": 1} or mined.groups[1].resources.people != 1:
		return false
	if mined.tile_resources["3,0"].amount != 19 or mined.tile_resources["-3,1"].amount != 8:
		return false
	if not _order(state, 1, "spawn_scout").is_empty():
		return false
	state = Dev.opening(2)
	var produced: Dictionary = PureStateSimulator.simulate_turn(state, {
		"terran": [_order(state, 1, "spawn_scout")],
		"zerg": [_order(state, 6, "spawn_fester_zergling")],
	}).next_state
	var terran: Dictionary = produced.groups[0]
	var zerg: Dictionary = produced.groups[1]
	return terran.units.size() == 5 and zerg.units.size() == 3 \
		and terran.units.back().def_path.ends_with("/scout.tres") \
		and zerg.units.back().def_path.ends_with("/zergling.tres") \
		and terran.resources.people == 0 and zerg.resources.people == 0


static func _pair() -> bool:
	var request := {"mode": "pair", "seed": 1, "max_turns": 2,
		"champion": "balanced", "challenger": "selective"}
	var result := Dev.run(request)
	if result.is_empty() or result.games.size() != 2:
		return false
	for index in 2:
		var game: Dictionary = result.games[index]
		var row: Dictionary = game.history[0]
		if game.challenger_group != Dev.SIDES[index] or game.status != "turn_limit" \
				or row.state_before != Dev.opening(1) or game.history[1].state_before != row.state_after or row.state_after.has("command_hexes"):
			return false
	request.mode = "audit"
	request.record = JSON.parse_string(JSON.stringify(result))
	if Dev.run(request) != {"verified": true}:
		return false
	var replay: Dictionary = request.record.games[0].history[0]
	replay.state_after.groups[0].units[0].health += 1
	if not Dev.run(request).is_empty():
		return false
	replay.state_after.groups[0].units[0].health -= 1
	replay.terran_actions.append(replay.terran_actions[0])
	return Dev.run(request).is_empty()


static func _elimination() -> bool:
	var state := Dev.opening(1)
	var marine: Dictionary = state.groups[0].units[1]
	var zergling: Dictionary = state.groups[1].units[0]
	marine.health = 1
	marine.cell = zergling.cell.duplicate()
	state.groups[0].units = [marine]
	state.groups[1].units = [zergling]
	var trace := {"history": [{
		"terran_actions": [_order(state, 2, "rest_no_energy")],
		"zerg_actions": [_order(state, 5, "reload")],
		"decision_times_ms": {"terran": 1, "zerg": 1},
	}]}
	var game := Dev.play_game({"initial_state": state, "max_turns": 1}, 0, trace)
	return game.get("status") == "terminal" and game.winner == "zerg" and game.termination_reason == "elimination"


static func _sentinel_pair() -> bool:
	var request := {"mode": "pair", "seed": 1, "max_turns": 2,
		"champion": "balanced", "challenger": "vanguard_sentinel"}
	var result := Dev.run(request)
	if result.is_empty() or result.games.size() != 2:
		return false
	var frozen := GameplayAI.handwritten_settings(8, 4, 8, 4)
	for flag in ["forecast_fire", "secure_entry", "vary_paths", "lead_shot", "spread_out",
			"measured_guard", "fast_intercept", "safe_exit", "supported_hold", "cover_fire",
			"cache_formation", "cache_cover_fire", "preserve_race", "race_shot", "vanguard_depth",
			"defensive_threat", "coordinated_plans", "tactical_trade", "stage_support",
			"hidden_memory", "hidden_fire", "hidden_home", "confirmed_losses"]:
		frozen[flag] = true
	for index in 2:
		var game: Dictionary = result.games[index]
		var side: String = Dev.SIDES[index]
		if game.get("policy_identity", {}).get("policy_revision") != "e3090005f6d838e31d9dbb7f00b474f67f7323a9" \
				or game.get("delivery") != "offline_expert":
			push_error("Missing development delivery and revision")
			return false
		if game.challenger_group != side or game.challenger_settings != frozen or game.challenger_budget_ms != 5000:
			return false
		var seat := GameplayAI.new()
		for row in game.history:
			var view := seat.observe(row.state_before, "fixture", row.turn, side, frozen)
			if PureStateHash.hash_state(view) != row.observation_sha256[side]:
				return false
			var progress: Dictionary = row.sentinel
			if progress.completed_stage != 2 or progress.completed_usec > 5000000 or progress.root_simulations < 1 \
					or progress.root_simulations > 16 or progress.simulations < progress.root_simulations:
				return false
			seat.confirm_eliminations(progress.confirmed_losses)
	request.mode = "audit"
	request.record = JSON.parse_string(JSON.stringify(result))
	if Dev.run(request) != {"verified": true}:
		return false
	var work: Dictionary = request.record.games[1].history[0].sentinel
	var saved := work.duplicate(true)
	for change in [{"completed_usec": 5000001}, {"root_simulations": 17}, {"confirmed_losses": [-1]}, {"unknown": true}]:
		work.merge(change, true)
		if not Dev.run(request).is_empty():
			return false
		work.clear()
		work.merge(saved)
	request.record.games[1].challenger_settings.hidden_memory = false
	return Dev.run(request).is_empty()


static func _sentinel_memory() -> bool:
	var state := Dev.opening(1)
	var marine: Dictionary = state.groups[0].units[1]
	var scout: Dictionary = state.groups[0].units[2]
	var zergling: Dictionary = state.groups[1].units[0]
	marine.health = 1
	marine.cell = zergling.cell.duplicate()
	scout.cell = [1, 0]
	state.groups[0].units = [marine, scout]
	state.groups[1].units = [zergling]
	var move := {}
	for action in PureStateLegalActions.get_legal_actions(state, 3):
		if action.action_key == "move_short" and action.end_point == [2, 0]:
			move = action
	var row := {"zerg_actions": [_order(state, 5, "reload")],
		"terran_actions": [_order(state, 2, "rest_no_energy"), move],
		"decision_times_ms": {"terran": 1, "zerg": 1},
		"sentinel": {"completed_stage": 0, "completed_usec": 50,
			"root_simulations": 0, "simulations": 0, "confirmed_losses": [2]}}
	var next := row.duplicate(true)
	next.sentinel.confirmed_losses = []
	var after: Dictionary = PureStateSimulator.simulate_turn(state, {
		"terran": row.terran_actions, "zerg": row.zerg_actions}).next_state
	next.terran_actions = [_order(after, 3, "rest_no_energy")]
	var pair := {"initial_state": state, "max_turns": 2, "challenger": "vanguard_sentinel"}
	var game := Dev.play_game(pair, 1, {"history": [row, next]})
	if game.is_empty() or game.history.size() != 2 or game.history[0].sentinel.confirmed_losses != [2]:
		return false
	var seat := GameplayAI.new()
	seat.observe(state, "test", 1, "zerg", game.challenger_settings)
	seat.confirm_eliminations([2])
	var view := seat.observe(after, "test", 2, "zerg", game.challenger_settings)
	return view.tracks.has(3) and not view.last_seen.has(2) \
		and game.history[1].observation_sha256.zerg == PureStateHash.hash_state(view)
