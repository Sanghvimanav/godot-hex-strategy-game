extends "res://tools/economy_transfer.gd"
## One synthetic simultaneous turn at Sentinel root width.


func _main() -> int:
	var args := OS.get_cmdline_user_args()
	var opening_data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var cells := []
	for unit in opening_data.initial.groups[0].units:
		cells.append(unit.cell)
	var world := Tactical.from_cells(cells)
	if args.size() > 4 and args[4] == "reverse":
		world.groups[0].units.reverse()
	var settings := Arena.search_settings(Arena.SENTINEL, "handwritten")
	settings.proposal_checkpoint = {"path": args[2], "sha256": args[3]}
	var result := {}
	var orders := {}
	for index in 2:
		var side: String = SIDES[index]
		var view := GameplayAI.new().observe(world, "fixture", 1, side, settings)
		if args.size() > 4 and args[4] == "invalid_value":
			# Right digest, wrong model type.
			settings.value_checkpoint = settings.proposal_checkpoint
			var planner := Planner.new()
			planner.start(world, "fixture", 1, side, SIDES[1-index], settings, Arena.EXPERT_MS)
			while not planner.is_finished():
				OS.delay_usec(200)
			var live := planner.commit("fixture", 1)
			orders[side] = live.actions
			var measured := GameplayAI.choose_actions(view, side, SIDES[1-index], settings)
			result[side] = {"fallback": live.fallback, "legal": Dev._legal_orders(view, side, live.actions) != null,
				"valid_for_measurement": measured.valid}
			continue
		var decision := GameplayAI.choose_actions(view, side, SIDES[1-index], settings)
		if not decision.valid or not decision.diagnostics.has("learned_proposal"):
			return 1
		var d: Dictionary = decision.diagnostics
		orders[side] = decision.actions
		result[side] = {"submitted": decision.actions, "proposal": d.learned_proposal,
			"simulations": d.simulations_run, "candidates": d.ranked_results.map(func(row): return row.actions)}
	var resolved := PureStateSimulator.simulate_turn(world, orders)
	return 0 if not resolved.recording.is_empty() and _save(args[1], result) else 1
