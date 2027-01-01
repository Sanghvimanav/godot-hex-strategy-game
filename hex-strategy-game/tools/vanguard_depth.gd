extends RefCounted
## Offline refinement of a completed cached Vanguard decision. The caller
## owns the monotonic deadline (including observation and the base search)
## and records the first positive poll for replay. Work here is incremental.
const Strength = preload("res://tools/vanguard_strength.gd")
# Revisit choices within one step of urgent defense credit. A pruned row's
# score is only an upper bound, never an input to the deeper comparison.
const CLOSE_GAP := PureStateOpponentResponseSearch.EARLY_RETURN_BONUS


static func refine(view: Dictionary, side: String, other: String, base: Dictionary, stop: Callable,
		synthetic_trace: Variant = null) -> Dictionary:
	if not stop.is_valid() or view.get("observer_group") != side or not base.get("valid", false) \
			or base.diagnostics.group_name != side or base.diagnostics.opponent_group_name != other \
			or not base.settings.fixed_other_group_actions.is_empty():
		return {"valid": false, "error": "depth_requires_observed_base"}
	var work := {"stop": "deadline", "total_simulations": 0, "interrupted_simulations": 0,
			"candidates": 0, "replies": 0, "completed_rows": [], "selected_rank": -1,
			"followups": 0, "changed": false}
	var result := {"valid": true, "error": "", "actions": base.actions, "diagnostics": {"depth": work}}
	if stop.call():
		return result
	var stage: Dictionary = base.diagnostics.get("tactical_trial", {}).get("stage_support", {})
	var ranked: Array = base.diagnostics.ranked_results
	var ranks := []
	var plans := []
	var replies := []
	var compared_stage := false
	for rank in ranked.size():
		var row: Dictionary = ranked[rank]
		if row.worst_response_actions not in replies:
			replies.append(row.worst_response_actions)
		if row.actions == base.actions:
			if work.selected_rank == -1:
				work.selected_rank = rank
				ranks.push_front(rank)
		elif row.actions not in plans:
			# Keep the best alternative on the other side of the staging
			# decision even when its immediate score is outside the close set.
			var contrast: bool = not stage.is_empty() and not compared_stage and (
					(row.actions == stage.actions) != (base.actions == stage.actions))
			if contrast or row.worst_case_score >= base.diagnostics.best_worst_case_score - CLOSE_GAP:
				compared_stage = compared_stage or contrast
				ranks.append(rank)
				plans.append(row.actions)
	if work.selected_rank == -1:
		return {"valid": false, "error": "depth_missing_incumbent"}
	work.candidates = ranks.size()
	if ranks.size() < 2:
		work.stop = "no_contest"
		return result

	# Add ordinary intent-diverse replies alongside the worst cases (which
	# can include a ForecastFire replacement). Freeze before any branch.
	var settings := Strength.settings()
	if base.settings.has("value_checkpoint"):
		settings.value_checkpoint = base.settings.value_checkpoint
		work.value_evaluations = 0
		work.value_sample = {}
	if base.settings.get("confirmed_losses", false):
		settings.confirmed_losses = true
	settings.own_max_plans = maxi(8, base.settings.own_max_plans)
	if stop.call():
		return result
	var pool := PureStatePlans.get_candidate_plans(view, other, settings.opponent_max_actions_per_unit,
			settings.opponent_max_plans * PureStateOpponentResponseSearch.SOURCE_POOL_MULTIPLIER, true)
	for reply in PureStatePlanIntents.select_opponent_candidates(view, other, pool, settings.opponent_max_plans):
		if reply.actions not in replies:
			replies.append(reply.actions)
	work.replies = replies.size()
	if synthetic_trace != null:
		synthetic_trace.begin(replies)
	var best := {}
	for rank in ranks:
		var before := int(work.total_simulations)
		var scores := []
		for reply in replies:
			var cell := _extend(view, side, other, ranked[rank].actions, reply, settings, stop, work, stage,
					ranked[rank].get("hidden_score", 0.0), synthetic_trace)
			if cell.has("error"):
				return {"valid": false, "error": cell.error, "diagnostics": result.diagnostics}
			if cell.is_empty() or stop.call():
				work.interrupted_simulations = work.total_simulations - before
				return result
			scores.append(cell.score)
			if synthetic_trace != null:
				synthetic_trace.record(rank, cell.score)
		var row := {"rank": rank, "worst": scores.min(), "average": scores.reduce(
				func(a, b): return a + b, 0.0) / scores.size()}
		work.completed_rows.append(row)
		if best.is_empty() or row.worst > best.worst or (row.worst == best.worst and row.average > best.average):
			best = row
			work.selected_rank = rank
			result.actions = ranked[rank].actions
			work.changed = result.actions != base.actions
	work.stop = "complete"
	return result


static func _extend(view: Dictionary, side: String, other: String, own: Array, reply: Array,
		settings: Dictionary, stop: Callable, work: Dictionary, stage: Dictionary = {}, hidden_score := 0.0,
		synthetic_trace: Variant = null) -> Dictionary:
	if stop.call():
		return {}
	var sim := PureStateSimulator.simulate_turn(view, {side: own, other: reply})
	var next: Dictionary = sim.next_state
	if synthetic_trace != null:
		synthetic_trace.observe_successor(next)
	work.total_simulations += 1
	var leaf := PureStateEvaluator.evaluate_breakdown(next, side)
	if leaf.terminal != 0 or leaf.draw or leaf.termination_reason != "":
		return {"score": leaf.total}
	if stop.call():
		return {}
	# Hypothetical sightings stay local. A previously visible enemy that
	# moved out of sight is remembered but cannot act in the new observation.
	var turn := int(view.get("turn_number", 1)) + 1
	var child := GameplayAI.new().observe(next, "branch", turn, side)
	child.turn_number = turn
	child.last_seen = view.get("last_seen", {}).merged(child.last_seen, true)
	if settings.get("confirmed_losses", false):
		for id in PureStateSimulator.visible_eliminations(view, sim.recording):
			child.last_seen.erase(id)
	if leaf.friendly_units == 0:
		return {"score": -PureStateEvaluator.TERMINAL_WEIGHT}
	var follow := GameplayAI.choose_actions(child, side, other, settings, stop)
	work.total_simulations += follow.diagnostics.get("simulations_run", 0)
	if not follow.valid:
		if follow.diagnostics.get("strength_interrupted", false):
			return {}
		return {"error": "depth_followup_failed"}
	if settings.has("value_checkpoint"):
		var trace: Dictionary = follow.diagnostics.get("value", {})
		if trace.get("sha256") != settings.value_checkpoint.sha256:
			return {"error": "missing_followup_value"}
		if work.value_evaluations == 0 and trace.evaluations > 0:
			work.value_sample = trace.sample
		work.value_evaluations += trace.evaluations
	work.followups += 1
	# Do not reward losing sight of a unit as if it had been killed.
	# Carry forward the modeled value plus only the gain from the new
	# observation. Terminal results always stand on their own.
	var worst: Dictionary = follow.diagnostics.best_worst_evaluation_breakdown
	var score := float(follow.diagnostics.best_worst_case_score)
	if worst.terminal == 0 and not worst.draw and worst.termination_reason == "":
		# The follow-up score replaces the root score. Preserve first-turn exposure once.
		score += hidden_score
		if not stage.is_empty():
			score += PureStateOpponentResponseSearch.StageSupport.adjustment(view, next, own, stage)
		score += leaf.total - PureStateEvaluator.evaluate(child, side)
	return {"score": score}
