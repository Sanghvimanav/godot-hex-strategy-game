extends RefCounted
## Offline diagnostic on a synthetic single-turn world. No Arena identity.
const Depth = preload("res://tools/vanguard_depth.gd")
const Strength = preload("res://tools/vanguard_strength.gd")
const ARMS := ["cached", "depth", "scoring", "both"]


static func compare(world: Dictionary, side: String, turn: int) -> Dictionary:
	if side not in ["terran", "zerg"] or turn < 1:
		return {"valid": false, "error": "invalid_seat_or_turn"}
	var arms := {}
	var view := {}
	for arm in ARMS:
		var row := _decide(world, side, turn, arm, Time.get_ticks_usec)
		if not row.get("valid", false):
			return {"valid": false, "arm": arm, "error": row.get("error", "invalid_decision")}
		if view.is_empty():
			view = row.observation
		if view != row.observation or not _replays(world, side, turn, arm, row):
			return {"valid": false, "arm": arm, "error": "observation_or_replay_mismatch"}
		row.erase("observation")
		arms[arm] = row
		row.changed_from_cached = row.actions != arms.cached.actions
		if not row.depth.is_empty():
			var reference: Dictionary = arms.scoring if arm == "both" else arms.cached
			if row.base_actions != reference.actions or row.base_simulations != reference.base_simulations:
				return {"valid": false, "arm": arm, "error": "base_mismatch"}
	return {"valid": true, "arms": arms}


static func _replays(world: Dictionary, side: String, turn: int, arm: String, row: Dictionary) -> bool:
	if row.elapsed_usec < 0 or row.elapsed_usec > Strength.LIMIT_US or row.deadline_poll < 0:
		return false
	if row.deadline_poll > 0 and row.elapsed_usec < Strength.LIMIT_US - Strength.RESERVE_US:
		return false
	var fresh := _decide(world, side, turn, arm, Time.get_ticks_usec, row.deadline_poll)
	if not fresh.get("valid", false):
		return false
	fresh.elapsed_usec = row.elapsed_usec
	return fresh == row


static func _decide(world: Dictionary, side: String, turn: int, arm: String, clock: Callable,
		replay_poll: int = -1) -> Dictionary:
	var start := int(clock.call())
	if arm not in ARMS:
		return {"valid": false, "error": "unknown_arm"}
	var other := "zerg" if side == "terran" else "terran"
	var scoring := arm in ["scoring", "both"]
	var config := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	config.cache_formation = true
	config.cache_cover_fire = true
	if scoring:
		config.preserve_race = true
		config.race_shot = true
	var base := GameplayAI.new().plan_turn(world, "synthetic", turn, side, other, config)
	if not base.get("valid", false) or base.settings != config:
		return {"valid": false, "error": "invalid_base"}
	var d: Dictionary = base.diagnostics
	if config.own_max_plans != 4 or config.opponent_max_plans != 4 \
			or not d.has_all(["formation_reuses", "cover_reuses", "simulations_run"]) \
			or d.simulations_run < 1 or d.simulations_run > 16:
		return {"valid": false, "error": "unexpected_cached_work"}
	var flags := {}
	for key in ["race_shot", "preserve_race"]:
		if d.has(key) != scoring or (scoring and not d[key].get("eligible") is bool):
			return {"valid": false, "error": "scoring_identity"}
		if scoring:
			flags[key] = d[key].eligible
	var row := {"valid": true, "observation": base.observation, "settings": config,
		"eligible": flags, "base_actions": base.actions.duplicate(true), "actions": base.actions,
		"base_simulations": d.simulations_run, "total_simulations": d.simulations_run,
		"depth": {}, "deadline_poll": 0}
	if arm in ["depth", "both"]:
		# Replay supplies the first positive poll, never the orders or scores.
		var checks := [0]
		var stop := func() -> bool:
			checks[0] += 1
			var elapsed := int(clock.call()) - start
			var expired := elapsed >= Strength.LIMIT_US - Strength.RESERVE_US
			if replay_poll >= 0:
				expired = checks[0] == replay_poll or elapsed > Strength.LIMIT_US
			if expired and row.deadline_poll == 0:
				row.deadline_poll = checks[0]
			return row.deadline_poll > 0
		var result := Depth.refine(base.observation, side, other, base, stop)
		if not result.get("valid", false):
			return {"valid": false, "error": result.get("error", "invalid_depth")}
		var work: Dictionary = result.diagnostics.depth
		if work.stop not in ["deadline", "complete", "no_contest"] \
				or (work.stop == "deadline") != (row.deadline_poll > 0) \
				or work.total_simulations < work.interrupted_simulations or work.interrupted_simulations < 0 \
				or work.changed != (result.actions != row.base_actions):
			return {"valid": false, "error": "invalid_depth_work"}
		row.depth = work
		row.actions = result.actions
		row.total_simulations += work.total_simulations
	var seen := {}
	for action in row.actions:
		if seen.has(action.unit_id) or not ServerTurnExecutor.validate_action(base.observation, action, side).valid:
			return {"valid": false, "error": "illegal_orders"}
		seen[action.unit_id] = true
	row.elapsed_usec = int(clock.call()) - start
	if row.elapsed_usec < 0 or row.elapsed_usec > Strength.LIMIT_US:
		return {"valid": false, "error": "decision_deadline", "elapsed_usec": row.elapsed_usec}
	return row
