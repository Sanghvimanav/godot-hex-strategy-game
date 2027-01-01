extends RefCounted
## Private evidence from the published Sentinel decision. Only the observer's
## legal options and capabilities are inference inputs.
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")
const Dev = preload("res://tools/full_game_dev.gd")


static func _synthetic_settings(settings: Dictionary) -> bool:
	# Never enter the optional ablation search or use submitted enemy orders.
	for key in ["proposal_checkpoint", "value_checkpoint", "reply_checkpoint"]:
		if settings.has(key):
			return false
	return settings.get("fixed_other_group_actions", {}).is_empty()


static func _repeat(view: Dictionary, side: String, other: String, settings: Dictionary, work: Dictionary,
		synthetic_trace: Variant = null) -> Dictionary:
	if synthetic_trace != null and (work.deadline_poll < 0 or not _synthetic_settings(settings)):
		return {"valid": false}
	var choice := GameplayAI.choose_actions(view, side, other, settings)
	if choice.valid and work.completed_stage == 2:
		choice.observation = view
		return GameplayAI.refine_vanguard(choice, side, other, Time.get_ticks_usec(), Callable(),
				int(work.deadline_poll), synthetic_trace)
	return choice


static func capture(row: Dictionary, side: String, other: String, choice: Dictionary, saved: Dictionary = {},
		synthetic_trace: Variant = null) -> bool:
	var view: Dictionary = choice.observation
	var work: Dictionary = row.work[side]
	if synthetic_trace != null:
		if not _synthetic_settings(choice.settings):
			return false
		if work.completed_stage != 0 and not Dev._bounded(work.completed_stage, 2):
			return false
		if work.deadline_poll != 0 and not Dev._bounded(work.deadline_poll, 2147483647):
			return false
		if not saved.is_empty() and (choice.has("diagnostics") or not saved.has("refinement_evidence")):
			return false
	row.inputs[side] = Inputs.from_view(view)
	if synthetic_trace != null and not saved.is_empty():
		var inputs = saved.get("inputs")
		if not inputs is Dictionary or inputs.get(side) != Dev._wire(row.inputs[side]):
			return false
	row.proposals[side] = null
	if work.completed_stage == 0:
		return synthetic_trace == null or synthetic_trace.publish(row, side, view, {}, saved)
	if not choice.has("diagnostics"):
		# Replay uses only the independently reconstructed observation. Pin
		# completed work, never the machine speed or the opponent's orders.
		choice = _repeat(view, side, other, choice.settings, work, synthetic_trace)
		if not choice.valid:
			return false
	var diagnostics: Dictionary = choice.diagnostics
	var depth: Dictionary = diagnostics.get("depth", {})
	if synthetic_trace != null and (Dev._wire(choice.settings) != Dev._wire(work.effective_settings) \
			or (work.completed_stage == 2) != (not depth.is_empty())):
		return false
	if diagnostics.simulations_run != work.simulations or diagnostics.get("base_simulations", work.simulations) != work.root_simulations \
			or depth.get("stop", "") != work.refinement_stop or depth.get("deadline_poll", 0) != work.deadline_poll \
			or choice.actions != row[side + "_actions"]:
		return false
	if choice.settings.get("audit_proposal_replies", false):
		row.insertion = diagnostics.insertion
		row.audit_replies = diagnostics.audit_replies
		if row.insertion.before.size() != row.insertion.after.size() \
				or row.insertion.before.size() > choice.settings.own_max_plans:
			return false
	if choice.settings.has("reply_checkpoint"):
		var reply: Dictionary = diagnostics.get("reply", {})
		if reply.get("sha256") != choice.settings.reply_checkpoint.sha256 or row.has("reply"):
			return false
		row.reply = reply
	if choice.settings.has("value_checkpoint"):
		var trace: Dictionary = diagnostics.get("value", {})
		if trace.get("sha256") != choice.settings.value_checkpoint.sha256 or row.has("value"):
			return false
		row.value = trace.duplicate()
		row.value.evaluations += depth.get("value_evaluations", 0)
		if row.value.evaluations > 0:
			var sample: Dictionary = trace.sample if trace.evaluations > 0 else depth.value_sample
			var turn := int(row.turn) + (1 if trace.evaluations > 0 else 2)
			var seen := GameplayAI.new().observe(sample.state, "value", turn, side)
			row.value.sample = {"state": seen, "inputs": Inputs.from_view(seen),
				"turn": turn, "prediction": sample.prediction}
	if choice.settings.has("proposal_checkpoint"):
		var model: Dictionary = diagnostics.get("learned_proposal", {})
		if model.get("sha256") != choice.settings.proposal_checkpoint.sha256:
			return false
		if row.has("models"):
			row.models[side] = model
		else:
			row.learned = model
	elif row.has("models"):
		return false
	if row.has("learned") and choice.settings.has("proposal_checkpoint"):
		if diagnostics.has("proposal_timing_usec"):
			# Replay verifies orders and work independently of machine speed.
			var times = diagnostics.proposal_timing_usec if saved.is_empty() else saved.get("proposal_timing_usec")
			if not times is Dictionary or times.size() != 4:
				return false
			var total := 0
			for phase in ["load", "encoding", "inference", "search"]:
				if not Dev._bounded(times.get(phase), work.completed_usec):
					return false
				total += int(times[phase])
			if total > work.completed_usec:
				return false
			row.proposal_timing_usec = times
		# Offline ablation only. Never publish this second search to the planner.
		var settings: Dictionary = choice.settings.duplicate(true)
		settings.erase("proposal_checkpoint")
		var started := Time.get_ticks_usec()
		var control := _repeat(view, side, other, settings, work)
		var elapsed_ms = (Time.get_ticks_usec() - started) / 1000.0
		if not saved.is_empty():
			# Replay verifies choices and work. Preserve the original measured clock.
			elapsed_ms = saved.get("control", {}).get("elapsed_ms")
		if not control.valid or typeof(elapsed_ms) not in [TYPE_FLOAT, TYPE_INT] or not is_finite(elapsed_ms) or elapsed_ms <= 0:
			return false
		if settings.get("audit_proposal_replies", false):
			if diagnostics.audit_replies != control.diagnostics.audit_replies \
					or row.insertion.before != control.diagnostics.insertion.after:
				return false
		row.control = {"elapsed_ms": elapsed_ms, "actions": control.actions, "simulations": control.diagnostics.simulations_run,
			"candidates": control.diagnostics.ranked_results.map(func(item): return item.actions)}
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
	return synthetic_trace == null or synthetic_trace.publish(row, side, view, depth, saved)
