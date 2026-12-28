extends RefCounted
## Development only. Widen own plans while keeping ForecastFire's four replies.
## Measure from before observation. Never use an incomplete iteration's ranking.
const LIMIT_US := ArenaPlaytestScenario.EXPERT_MS * 1000
const RESERVE_US := LIMIT_US - ArenaPlaytestScenario.REFINEMENT_MS * 1000

static func plan_turn(seat: GameplayAI, world: Dictionary, match_id: String, turn: int,
		side: String, other: String) -> Dictionary:
	return _timed(seat, world, match_id, turn, side, other, Time.get_ticks_usec)


static func _timed(seat: RefCounted, world: Dictionary, match_id: String, turn: int,
		side: String, other: String, clock: Callable, replay_poll: int = -1) -> Dictionary:
	var start := int(clock.call())
	var view: Dictionary = seat.observe(world, match_id, turn, side)
	view.turn_number = turn
	# The first true stop poll determines the exact interrupted work, including
	# setup and proposal checks. Replay supplies only that boundary, never orders.
	var polls := [0]
	var stop := func() -> bool:
		polls[0] += 1
		var elapsed := int(clock.call()) - start
		if replay_poll < 0:
			return elapsed >= LIMIT_US - RESERVE_US
		return polls[0] == replay_poll or elapsed > LIMIT_US
	var result := _expand(view, side, other, stop, seat.get_script())
	result.observation = view
	var elapsed := int(clock.call()) - start
	if elapsed < 0 or elapsed > LIMIT_US:
		return {"valid": false, "error": "strength_deadline", "elapsed_usec": elapsed}
	if result.valid:
		result.diagnostics.strength.elapsed_usec = elapsed
		if result.diagnostics.strength.stop == "deadline":
			result.diagnostics.strength.deadline_poll = polls[0]
	return result


static func _expand(view: Dictionary, side: String, other: String, stop: Callable, policy: Script = GameplayAI) -> Dictionary:
	var settings := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	settings.cache_formation = true
	settings.cache_cover_fire = true
	var best: Dictionary = policy.choose_actions(view, side, other, settings)
	if not best.valid:
		return best
	var widths := [4]
	var total := int(best.diagnostics.simulations_run)
	var interrupted := 0
	var stable := 1
	var reason := "deadline"
	settings.strength_widen = true
	while not stop.call():
		settings.own_max_plans *= 2
		var next: Dictionary = policy.choose_actions(view, side, other, settings, stop)
		total += int(next.diagnostics.get("simulations_run", 0))
		if not next.valid:
			if next.diagnostics.get("strength_interrupted", false):
				interrupted = int(next.diagnostics.get("simulations_run", 0))
				break
			return next
		widths.append(settings.own_max_plans)
		stable = stable + 1 if best.actions == next.actions else 1
		best = next
		if best.diagnostics.own_source_candidates < settings.own_max_plans:
			reason = "exhausted"
			break
		if stable >= 3:
			reason = "stable"
			break
	best.diagnostics.strength = {"widths": widths, "stop": reason, "total_simulations": total,
			"interrupted_simulations": interrupted}
	return best


## Use one instance per rollout seat, with its own observation memory.
static func settings() -> Dictionary:
	var config := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten")
	config.cache_formation = true
	config.cache_cover_fire = true
	config.strength_widen = true
	return config
