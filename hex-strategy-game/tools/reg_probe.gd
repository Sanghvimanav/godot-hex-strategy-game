extends Node

const Search = preload("res://src/simulation/pure_state_opponent_response_search.gd")


func _ready() -> void:
	var definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	for fixture in [[620001, "zerg", 1, 11], [620002, "terran", 2, 11], [620004, "terran", 3, 12]]:
		for first in [false, true]:
			for later in [false, true]:
				var result := _branch(fixture, first, later)
				if result.is_empty():
					get_tree().quit(1)
					return
				print("CASE ", JSON.stringify(result))
	get_tree().quit()


func _branch(fixture: Array, first: bool, later: bool) -> Dictionary:
	var own: String = fixture[1]
	var enemy := "zerg" if own == "terran" else "terran"
	var state := PureStateArenaSuite.build_generated_state(fixture[0], "fast", "compact_v1")
	PureStateCommandHexRules.ensure_command_hexes(state, "terran", "zerg")
	var seat := GameplayAI.new()
	var other := GameplayAI.new()
	var balanced := GameplayAI.handwritten_settings(8, 4, 8, 4)
	var selected := balanced.duplicate()
	selected.selective_depth = true
	var history := []
	for turn in range(1, fixture[3] + 1):
		var selective := first if turn == fixture[2] else later
		var decision := seat.plan_turn(state, "rollout", turn, own, enemy, selected if selective else balanced)
		var reply := other.plan_turn(state, "rollout", turn, enemy, own, balanced)
		if not decision.valid or not reply.valid:
			return {}
		if turn == fixture[2] and not later:
			_report_rows(decision, reply.actions, own, enemy, first)
		var step := PureStateGameRollout.resolve_joint_turn(state, own, decision.actions, enemy, reply.actions)
		state = step.next_state
		history.append({
			own: decision.actions, enemy: reply.actions, "occ": step.capture.occupants,
			"score": PureStateEvaluator.evaluate(state, own),
			"alive": PureStateCommandHexRules.alive_counts(state, own, enemy),
		})
		if not step.outcome.termination_reason.is_empty():
			return {
				"seed": fixture[0], "own": own, "first": first, "later": later,
				"history": history, "outcome": step.outcome,
			}
	return {}


func _report_rows(decision: Dictionary, actual: Array, own: String, enemy: String, first: bool) -> void:
	var view: Dictionary = decision.observation
	var pool := PureStatePlans.get_candidate_plans(view, enemy, 8, 4 * Search.SOURCE_POOL_MULTIPLIER, true)
	var replies := PureStatePlanIntents.select_opponent_candidates(view, enemy, pool, 4)
	for ranked in decision.diagnostics.ranked_results:
		var row := {
			"s": first, "actions": ranked.actions, "bound": ranked.worst_case_score,
			"visited": ranked.responses_considered, "replies": [], "proposal": ranked.proposal_score,
		}
		# Complete the full matrix once, independent of search pruning. Compare
		# the chosen plan with the real reply separately after both commitments.
		if not first:
			for candidate in replies:
				row.replies.append(_leaf(view, own, ranked.actions, enemy, candidate.actions))
		if ranked.actions == decision.actions:
			var visible_reply := []
			for side in view.groups:
				if side.name == enemy:
					for unit in side.units:
						for action in actual:
							if action.unit_id == unit.unit_id:
								visible_reply.append(action)
			row.actual = _leaf(view, own, ranked.actions, enemy, visible_reply)
			row.view = JSON.stringify(view).sha256_text()
			if not first:
				var critical: Dictionary = row.replies[0]
				for item in row.replies:
					if item.s < critical.s:
						critical = item
				row.critical = _alternatives(view, own, ranked.actions, enemy, critical)
			else:
				row.same_reply = _alternatives(view, own, ranked.actions, enemy, row.actual)
		print("ROW ", JSON.stringify(row))


func _leaf(view: Dictionary, own: String, actions: Array, enemy: String, reply: Array) -> Dictionary:
	var step := PureStateGameRollout.resolve_joint_turn(view, own, actions, enemy, reply)
	var depth := {"fits": true, "lethal": 0, "capture": 0, "continued": 0, "budget_skips": 0}
	var result := Search._continue_threat(step.next_state, own, enemy, depth)
	var score := PureStateEvaluator.evaluate(step.next_state, own)
	return {
		"reply": reply, "c": score, "s": result.get("total", score),
		"forecast": result.get("continuation_orders", {}), "depth": depth,
	}


func _alternatives(view: Dictionary, own: String, actions: Array, enemy: String, leaf: Dictionary) -> Array:
	# Cross the greedy forecast with separately replanned orders on the
	# same hypothetical board. Never provide the opponent's commitment.
	var results := []
	if leaf.forecast.is_empty():
		return results
	var state: Dictionary = PureStateGameRollout.resolve_joint_turn(view, own, actions, enemy, leaf.reply).next_state
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4)
	var us := GameplayAI.new().plan_turn(state, "probe", 1, own, enemy, settings)
	var them := GameplayAI.new().plan_turn(state, "probe", 1, enemy, own, settings)
	for a in [leaf.forecast[own], us.actions]:
		for b in [leaf.forecast[enemy], them.actions]:
			var step := PureStateGameRollout.resolve_joint_turn(state, own, a, enemy, b)
			results.append({
				own: a, enemy: b, "score": PureStateEvaluator.evaluate(step.next_state, own),
				"occ": step.capture.occupants, "terminal": step.outcome,
			})
	return results
