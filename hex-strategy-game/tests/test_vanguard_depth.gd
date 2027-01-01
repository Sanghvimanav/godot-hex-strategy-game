extends RefCounted
const Depth = preload("res://tools/vanguard_depth.gd")
const SearchTests = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Targets = preload("res://tools/tactical_targets.gd")
const Evidence = preload("res://tools/refinement_evidence.gd")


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
	var fixed := settings.duplicate(true)
	fixed.exploration_seed = 333
	for side in ["zerg", "terran"]:
		var opening := world.duplicate(true)
		if side == "terran":
			var enemy: Dictionary = opening.groups[1].units[0]
			enemy.health = enemy.max_health
			# Command defense leaves only one eligible Terran plan in this position.
			opening.erase("command_hexes")
		if not _round_trip(opening, side, fixed):
			tests._fail("private fixed-work refinement replay for " + side)
			return false
	for poll in [1, 8, polls[0]]:
		if not _round_trip(world, "zerg", fixed, poll):
			tests._fail("interrupted comparison exposed cells at poll " + str(poll))
			return false
	if not _equal_summaries():
		tests._fail("equal summaries must retain reply order and distinct successors")
		return false
	var single := GameplayAI.handwritten_settings(4, 1, 4, 4)
	if not _round_trip(world, "zerg", single, 0, "no_contest"):
		tests._fail("a single candidate cannot supply a comparison")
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
	# Equal worst and mean must keep the incumbent in the actual refinement.
	var fog_rows: Array = fog.diagnostics.depth.completed_rows
	var tied := false
	for row in fog_rows.slice(1):
		if row.worst == fog_rows[0].worst and row.average == fog_rows[0].average:
			tied = true
	var traced := _decision(world, "zerg", "terran", settings, 0, Evidence.new())
	if not tied or traced.is_empty() or traced.zerg_actions != fog.actions \
			or traced.proposals.zerg.refined != fog_rows or traced.proposals.zerg.selected_rank != fog_rows[0].rank:
		tests._fail("the open Zerg comparison must replay a tie with the incumbent")
		return false
	for row in fog_rows:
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


static func _decision(world: Dictionary, side: String, other: String, settings: Dictionary,
		poll: int, trace: Variant) -> Dictionary:
	var started := Time.get_ticks_usec()
	var view := _observe(world, side, settings)
	var choice := Targets._repeat(view, side, other, settings, {"completed_stage": 2, "deadline_poll": poll}, trace)
	if not choice.valid or not _within_budget(started):
		return {}
	var d: Dictionary = choice.diagnostics
	var work := {"effective_settings": choice.settings, "completed_stage": 2,
		"interrupted": d.depth.stop == "deadline", "refinement_stop": d.depth.stop,
		"deadline_poll": d.depth.deadline_poll, "root_simulations": d.base_simulations,
		"simulations": d.simulations_run}
	var row := {"turn": 1, "work": {side: work}, "inputs": {}, "proposals": {}}
	row[side + "_actions"] = choice.actions
	return row if Targets.capture(row, side, other, choice, {}, trace) and _within_budget(started) else {}


static func _observe(world: Dictionary, side: String, settings: Dictionary) -> Dictionary:
	var view := GameplayAI.new().observe(world, "333", 1, side, settings)
	view.turn_number = 1
	return view


static func _round_trip(world: Dictionary, side: String, settings: Dictionary,
		poll := 0, expected := "complete") -> bool:
	var other := "terran" if side == "zerg" else "zerg"
	var plain := _decision(world, side, other, settings, poll, null)
	var traced := _decision(world, side, other, settings, poll, Evidence.new())
	if plain.is_empty() or traced.is_empty() or Evidence.status(plain, side) != "unavailable":
		return false
	var saved := Targets.Dev._wire(traced)
	traced.erase("refinement_evidence")
	if traced != plain or plain.work[side].deadline_poll != poll:
		return false
	var item: Dictionary = saved.refinement_evidence[side]
	if Evidence.status(saved, side) != ("deadline" if poll else expected):
		return false
	if item.status == "complete":
		if item.rows.size() < 2 or item.reply_ids.is_empty() or not _reject_changes(saved, side, other, world, settings):
			return false
	elif item.has("rows") or item.has("reply_ids"):
		return false
	for i in item.get("rows", []).size():
		var row: Dictionary = item.rows[i]
		var summary: Dictionary = saved.proposals[side].refined[i]
		if row.rank != summary.rank or row.cells.size() != item.reply_ids.size():
			return false
		var scores: Array = row.cells.map(func(cell): return cell.score_f64.hex_decode().decode_double(0))
		var mean: float = scores.reduce(func(a, b): return a + b, 0.0) / scores.size()
		if Targets.Dev._wire({"worst": scores.min(), "average": mean}) != {
				"worst": summary.worst, "average": summary.average}:
			return false
	var changes := ["resources", "orders"] if item.status == "complete" else ["none"]
	for change in changes:
		var changed := world.duplicate(true)
		for group in changed.groups:
			if group.name != other:
				continue
			if change == "resources":
				group.resources = {"hidden": 333}
			elif change == "orders":
				var legal := PureStateLegalActions.get_legal_actions(world, group.units[0].unit_id)
				if legal.is_empty():
					return false
				changed.player_actions = {other: [legal.back()]}
		if not _verify(saved, side, other, changed, settings, Evidence.new()):
			return false
	if poll == 1:
		var legacy := Targets.Dev._wire(plain)
		return _verify(legacy, side, other, world, settings, null) \
			and _verify(legacy, side, other, world, settings, Evidence.new(), false)
	return true


static func _within_budget(started: int) -> bool:
	return Time.get_ticks_usec() - started <= Targets.Dev.EXPERT_MS * 1000


static func _verify(saved: Dictionary, side: String, other: String, world: Dictionary,
		settings: Dictionary, trace: Variant, expected := true) -> bool:
	var started := Time.get_ticks_usec()
	var view := _observe(world, side, settings)
	var replay := {"turn": 1, "inputs": {}, "proposals": {}, "work": saved.work.duplicate(true)}
	replay[side + "_actions"] = Targets.Dev._legal_orders(view, side, saved[side + "_actions"])
	var stub := {"observation": view, "settings": settings}
	var accepted := Targets.capture(replay, side, other, stub, saved, trace)
	if not _within_budget(started) or accepted != expected:
		return false
	return not accepted or Targets.Dev._wire(replay) == saved



static func _reject_changes(saved: Dictionary, side: String, other: String, world: Dictionary,
		settings: Dictionary) -> bool:
	for field in ["inputs", "reply", "score", "successor", "work", "missing", "duplicate", "rank", "version", "absent",
			"poll", "stage", "stop", "proposal", "observation", "seat"]:
		var bad := saved.duplicate(true)
		var copy: Dictionary = bad.refinement_evidence[side]
		var cells: Array = copy.rows[0].cells
		match field:
			"inputs": bad.inputs[side] = {}
			"reply": copy.reply_ids[0] = "changed"
			"score": cells[0].score_f64 = "changed"
			"successor": cells[0].successor_sha256 = "changed"
			"work": bad.work[side].simulations += 1
			"poll": bad.work[side].deadline_poll += 1
			"stage": bad.work[side].completed_stage = 1
			"stop": bad.work[side].refinement_stop = "deadline"
			"proposal": bad.proposals[side].refined[0].average += 1
			"observation": copy.observation_sha256 = "changed"
			"seat": copy.side = "changed"
			"missing": cells.pop_back()
			"duplicate": cells.append(cells[0])
			"rank": copy.rows[1].rank = copy.rows[0].rank
			"version": copy.version = 999
			"absent": bad.erase("refinement_evidence")
		if not _verify(bad, side, other, world, settings, Evidence.new(), false):
			push_error("Unexpected replay result for " + side + " " + field)
			return false
	return true


static func _equal_summaries() -> bool:
	var trace := Evidence.new()
	trace.begin([[1], [2]])
	var proposal := {"version": 1, "plans": [{}, {}, {}, {}], "selected_rank": 0, "refined": []}
	for rank in 4:
		proposal.refined.append({"rank": rank, "worst": 2.125, "average": 5.125})
		for column in 2:
			trace.observe_successor({"cell": column + (1 if rank == 3 else 0)})
			trace.record(rank, 2.125 if (column == 0) != (rank == 2) else 8.125)
	var depth := {"interrupted_simulations": 0, "candidates": 4, "replies": 2, "selected_rank": 0, "stop": "complete"}
	var work := {"completed_stage": 2, "interrupted": false, "deadline_poll": 0}
	var row := {"turn": 1, "proposals": {"zerg": proposal}, "work": {"zerg": work}}
	if not trace.publish(row, "zerg", {"observer_group": "zerg"}, depth, {}) or proposal.selected_rank != 0:
		return false
	var saved := Targets.Dev._wire(row)
	var rows: Array = saved.refinement_evidence.zerg.rows
	trace.rows[3].cells.pop_back()
	if Targets.Dev._wire(row) != saved or trace.publish(row, "zerg", {"observer_group": "zerg"}, depth, {}):
		return false
	return rows[0].cells == rows[1].cells and rows[0].cells[0].score_f64 == rows[2].cells[1].score_f64 \
		and rows[0].cells[0].score_f64 != rows[2].cells[0].score_f64 \
		and rows[0].cells[0].score_f64 == rows[3].cells[0].score_f64 \
		and rows[0].cells[0].successor_sha256 != rows[3].cells[0].successor_sha256
