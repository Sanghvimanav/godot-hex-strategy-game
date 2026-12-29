extends RefCounted

const Strength = preload("res://tools/vanguard_strength.gd")

var _seat: RefCounted
var trace := []

func _init(seat: RefCounted) -> void:
	_seat = seat

func plan_turn(world: Dictionary, match_id: String, turn: int, side: String, other: String,
		requested: Dictionary) -> Dictionary:
	return _plan(world, match_id, turn, side, other, requested, -1)


func replay_turn(world: Dictionary, match_id: String, turn: int, side: String, other: String,
		requested: Dictionary, work: Dictionary) -> Dictionary:
	var poll := 0 # No deadline in the recorded search.
	if work.get("stop") == "deadline":
		if not work.get("deadline_poll") is int or work.deadline_poll < 1 \
				or work.elapsed_usec < Strength.LIMIT_US - Strength.RESERVE_US:
			return {"valid": false, "error": "invalid_strength_cutoff"}
		poll = work.deadline_poll
	return _plan(world, match_id, turn, side, other, requested, poll)


func _plan(world: Dictionary, match_id: String, turn: int, side: String, other: String,
		requested: Dictionary, replay_poll: int) -> Dictionary:
	var start := Time.get_ticks_usec()
	if requested != Strength.settings():
		return {"valid": false, "error": "unexpected_strength_settings"}
	var result := Strength._timed(_seat, world, match_id, turn, side, other, Time.get_ticks_usec, replay_poll)
	if not result.valid:
		return result
	var d: Dictionary = result.diagnostics
	var work: Dictionary = d.strength
	var last: int = work.widths.back()
	var expected := requested.duplicate(true)
	expected.own_max_plans = last
	if last == 4:
		expected.erase("strength_widen")
	if result.settings != expected or d.get("strength_width", 4) != last:
		return {"valid": false, "error": "strength_identity_mismatch"}
	d.simulations_run = work.total_simulations
	result.settings = requested.duplicate(true)
	work.elapsed_usec = Time.get_ticks_usec() - start
	if work.elapsed_usec > Strength.LIMIT_US:
		return {"valid": false, "error": "strength_deadline", "elapsed_usec": work.elapsed_usec}
	d.elapsed_ms = work.elapsed_usec / 1000.0
	trace.append(work.duplicate(true))
	return result
