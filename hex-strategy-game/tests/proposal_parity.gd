extends "res://tools/economy_transfer.gd"
## Compare the Arena rehearsal with an independent local planner on its opening.


func _main() -> int:
	var args := OS.get_cmdline_user_args()
	var request: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	if request.get("mode") != "rehearse" or request.get("map_profile") != COMPARISON or request.get("seed") != 20001:
		return 1
	var pair := evaluate(request)
	if pair.is_empty():
		return 1
	var results := {}
	for game in pair.games:
		var side: String = game.challenger_group
		var row: Dictionary = game.history[0]
		var work: Dictionary = row.work[side]
		var settings := Arena.search_settings(Arena.SENTINEL, "handwritten")
		settings.proposal_checkpoint = Arena.Proposal.resolve_checkpoint(request.checkpoint)
		# Trace the native decoder outside the timed searches.
		var trace := []
		var model := Arena.Proposal.load_checkpoint(settings.proposal_checkpoint)
		if model.is_empty():
			return 1
		var native := Arena.Proposal.propose(row.views[side], row.inputs[side], model, trace)
		results[side] = {"trace": trace, "native": native, "view": row.views[side], "inputs": row.inputs[side],
			"arena": {"proposal": row.learned, "submitted": row[side + "_actions"],
				"simulations": work.simulations, "stage": work.completed_stage,
				"root": work.root_simulations, "stop": work.refinement_stop, "poll": work.deadline_poll,
				"completed_usec": work.completed_usec, "elapsed_usec": row.decision_times_ms[side] * 1000}}
		for mode in ["local", "early", "deadline"]:
			var planner := Planner.new()
			var budget := 100 if mode == "deadline" else Arena.EXPERT_MS
			planner.start(pair.initial, str(pair.seed), 1, side, game.champion_group, settings, budget)
			if mode == "local":
				while not planner.is_finished():
					OS.delay_usec(200)
			elif mode == "deadline":
				OS.delay_msec(budget)
			var choice := planner.commit(str(pair.seed), 1)
			if not choice.valid or choice.observation != row.views[side] or choice.settings != work.effective_settings:
				return 1
			var d: Dictionary = choice.diagnostics
			var depth: Dictionary = d.get("depth", {})
			var simulations: int = d.get("simulations_run", 0)
			results[side][mode] = {"proposal": d.get("learned_proposal", {}), "submitted": choice.actions,
				"simulations": simulations, "root": d.get("base_simulations", simulations),
				"stop": depth.get("stop", ""), "poll": depth.get("deadline_poll", 0),
				"stage": choice.completed_stage, "fallback": choice.fallback, "budget_ms": choice.budget_ms,
				"early_submit": choice.early_submit, "elapsed_usec": choice.elapsed_usec,
				"completed_usec": choice.completed_usec}
	return 0 if _save(args[1], results) else 1
