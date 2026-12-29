extends RefCounted
## Private evidence from the published Sentinel decision. Only the observer's
## legal options and capabilities are inference inputs.
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")
const Dev = preload("res://tools/full_game_dev.gd")


static func capture(row: Dictionary, side: String, other: String, choice: Dictionary) -> bool:
	var view: Dictionary = choice.observation
	var work: Dictionary = row.work[side]
	row.inputs[side] = Inputs.from_view(view)
	row.proposals[side] = null
	if work.completed_stage == 0:
		return true
	if not choice.has("diagnostics"):
		# Replay uses only the independently reconstructed observation. Pin
		# completed work, never the machine speed or the opponent's orders.
		choice = GameplayAI.choose_actions(view, side, other, choice.settings)
		if not choice.valid:
			return false
		if work.completed_stage == 2:
			choice.observation = view
			choice = GameplayAI.refine_vanguard(choice, side, other, Time.get_ticks_usec(), Callable(), int(work.deadline_poll))
			if not choice.valid:
				return false
	var diagnostics: Dictionary = choice.diagnostics
	var depth: Dictionary = diagnostics.get("depth", {})
	if diagnostics.simulations_run != work.simulations or diagnostics.get("base_simulations", work.simulations) != work.root_simulations \
			or depth.get("stop", "") != work.refinement_stop or depth.get("deadline_poll", 0) != work.deadline_poll \
			or choice.actions != row[side + "_actions"]:
		return false
	var plans := []
	var selected := -1
	for candidate in diagnostics.ranked_results:
		if Dev._legal_orders(view, side, candidate.actions) == null:
			return false
		if candidate.actions == choice.actions and selected == -1:
			selected = plans.size()
		plans.append({"actions": candidate.actions, "proposal_score": candidate.proposal_score,
			"worst_case_score": candidate.worst_case_score, "average_score": candidate.average_score,
			"pruned": candidate.pruned, "responses_considered": candidate.responses_considered,
			"responses_total": candidate.responses_total})
	if selected < 0:
		return false
	row.proposals[side] = {"version": 1, "plans": plans, "selected_rank": selected,
		"refined": depth.get("completed_rows", []), "competitive_mixture": null,
		"exploration_profile": choice.settings.exploration_profile, "exploration_seed": choice.settings.exploration_seed}
	return true
