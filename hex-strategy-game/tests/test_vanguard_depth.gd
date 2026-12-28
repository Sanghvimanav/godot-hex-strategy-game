extends RefCounted
const Depth = preload("res://tools/vanguard_depth.gd")
const SearchTests = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	var world := SearchTests._one_hp_zergling_vs_marine_state()
	world.command_hexes = {"terran": [-2, -1], "zerg": [1, 0]}
	var view := GameplayAI.new().observe(world, "depth", 1, "zerg")
	view.turn_number = 1
	var settings := Depth.Strength.settings()
	settings.erase("strength_widen")
	var base := GameplayAI.choose_actions(view, "zerg", "terran", settings)
	var frozen := [view, base].duplicate(true)
	var polls := [0]
	var full := Depth.refine(view, "zerg", "terran", base, func():
		polls[0] += 1
		return false)
	if not full.valid or [view, base] != frozen:
		tests._fail("depth must refine without mutating its inputs")
		return false
	var work: Dictionary = full.diagnostics.depth
	if work.stop != "complete" or work.completed_rows.size() != 3 or work.replies != 4 \
			or work.followups != 12 or work.total_simulations <= work.followups \
			or work.completed_rows[0].worst <= work.completed_rows[1].worst or full.actions != base.actions:
		tests._fail("compare all close plans against the same replies and prefer the safer continuation")
		return false
	var immediate := _cut(view, base, 1)
	var partial := _cut(view, base, 8)
	var early: Dictionary = partial.diagnostics.depth
	if immediate.actions != base.actions or immediate.diagnostics.depth.total_simulations != 0 \
			or partial.actions != base.actions or not early.completed_rows.is_empty() \
			or early.total_simulations <= 1 or early.total_simulations != early.interrupted_simulations:
		tests._fail("even an interruption inside a follow-up must count discarded simulations")
		return false
	var late := _cut(view, base, polls[0])
	var interrupted: Dictionary = late.diagnostics.depth
	if interrupted.stop != "deadline" or interrupted.completed_rows != work.completed_rows.slice(0, 2) \
			or interrupted.interrupted_simulations <= 0 or interrupted.total_simulations != work.total_simulations \
			or late != _cut(view, base, polls[0]):
		tests._fail("replay a final-cell cutoff without publishing an incomplete row")
		return false
	if Depth.refine(world, "zerg", "terran", base, func(): return false).valid:
		tests._fail("depth requires the seat observation")
		return false
	world.erase("command_hexes")
	view = GameplayAI.new().observe(world, "depth", 1, "zerg")
	view.turn_number = 1
	base = GameplayAI.choose_actions(view, "zerg", "terran", settings)
	var fog := Depth.refine(view, "zerg", "terran", base, func(): return false)
	if not fog.valid or fog.diagnostics.depth.stop != "complete" \
			or fog.diagnostics.depth.completed_rows.size() < 2 or fog.diagnostics.depth.followups <= 0:
		tests._fail("fog fixture must compare multiple complete plans with follow-ups")
		return false
	for row in fog.diagnostics.depth.completed_rows:
		if not is_equal_approx(row.average, row.worst) or fog.actions != base.actions:
			tests._fail("losing sight of a living Marine must not score as an elimination")
			return false
	tests._pass("offline Vanguard depth compares complete simultaneous continuations and replays cutoffs")
	return true


static func _cut(view: Dictionary, base: Dictionary, poll: int) -> Dictionary:
	var count := [0]
	return Depth.refine(view, "zerg", "terran", base, func():
		count[0] += 1
		return count[0] == poll)
