extends Node
## Offline #140 diagnostic. Only recorded orders advance the state.


func _ready() -> void:
	get_tree().quit(0 if _run() else 1)


func _run() -> bool:
	var args := OS.get_cmdline_user_args()
	if args.size() != 1:
		push_error("Pass a private copy of the pilot artifacts directory after --")
		return false
	var project := ProjectSettings.globalize_path("res://")
	var path := project.path_join("../docs/ai/pilot140/audit.json")
	var audit = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not audit is Dictionary or not audit.has("arms"):
		return false
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var report := {}
	for flag in ["distinct_threats", "joint_edits"]:
		var slug: String = flag.replace("_", "-")
		var trial := "exp-p140-trial-%s:1" % slug
		var control := "exp-p140-control-%s:1" % slug
		var counts := {}
		var ids: Dictionary = audit.arms[trial].receipts
		if ids.size() != 16 or audit.arms[control].receipts.size() != 16:
			return false
		for id in ids:
			var control_receipt := _receipt(args[0], audit.arms, control, id)
			var trial_receipt := _receipt(args[0], audit.arms, trial, id)
			if control_receipt.is_empty() or trial_receipt.is_empty() or not _compare(control_receipt, trial_receipt, flag, counts):
				push_error("Receipt or replay mismatch in %s / %s" % [trial, id])
				return false
		report[flag] = counts
	print(JSON.stringify(report, "  "))
	return true


func _receipt(root: String, arms: Dictionary, arm: String, id: String) -> Dictionary:
	var digest: String = arms[arm].receipts[id]
	var path := root.path_join(arm).path_join(digest)
	if not FileAccess.file_exists(path) or FileAccess.get_sha256(path) != digest:
		return {}
	var receipt = JSON.parse_string(FileAccess.get_file_as_string(path))
	if receipt.trace.game_id != id or receipt.manifest.games[0].game_id != id:
		return {}
	return receipt


func _compare(control_receipt: Dictionary, trial_receipt: Dictionary, flag: String, counts: Dictionary) -> bool:
	var info: Dictionary = trial_receipt.manifest.games[0]
	var group: String = info.challenger_group
	var control_info: Dictionary = control_receipt.manifest.games[0]
	if group != control_info.challenger_group or info.champion_group != control_info.champion_group:
		return false
	var initial := PureStateArenaSuite.build_generated_state(
		int(info.scenario_seed), trial_receipt.manifest.preset, info.map_profile
	)
	if PureStateHash.hash_state(initial) != info.start_sha256 or control_info.start_sha256 != info.start_sha256:
		return false
	var orders := []
	for turn in trial_receipt.trace.history:
		orders.append({"terran": turn.terran_actions, "zerg": turn.zerg_actions})
	if orders.size() != control_receipt.trace.history.size() or orders.is_empty():
		return false
	var replay := PureStateGameRollout.replay_turns(initial, "terran", "zerg", orders)
	if not replay.valid or replay.history.size() != orders.size():
		return false
	if PureStateHash.hash_state(replay.final_state) != info.final_sha256 or control_info.final_sha256 != info.final_sha256:
		return false

	# Independent seat memory for the two settings, retained across turns.
	var baseline := GameplayAI.new()
	var trial := GameplayAI.new()
	var settings: Dictionary = trial_receipt.manifest.challenger_settings.duplicate(true)
	settings.trace_replacements = true
	for i in orders.size():
		var control_turn: Dictionary = control_receipt.trace.history[i]
		var trial_turn: Dictionary = trial_receipt.trace.history[i]
		if control_turn.terran_actions != trial_turn.terran_actions or control_turn.zerg_actions != trial_turn.zerg_actions:
			return false
		var state: Dictionary = replay.history[i].state_before
		var control := baseline.plan_turn(
			state, "rollout", i + 1, group, info.champion_group, control_receipt.manifest.challenger_settings
		)
		var candidate := trial.plan_turn(state, "rollout", i + 1, group, info.champion_group, settings)
		if not _matches(control, control_turn, group) or not _matches(candidate, trial_turn, group):
			push_error("Decision mismatch at turn %d" % (i + 1))
			return false
		var event: Dictionary = candidate.diagnostics.get("replacement_trace", {}).get(flag, {})
		if event.is_empty():
			return false
		_record(counts, group, flag, event, control, candidate)
	return true


func _record(counts: Dictionary, group: String, flag: String, event: Dictionary,
		control: Dictionary, candidate: Dictionary) -> void:
	if not counts.has(group):
		counts[group] = {"decisions": 0, "eligible": 0, "replaced": 0, "changed_orders": 0, "reasons": {}}
	var row: Dictionary = counts[group]
	row.decisions += 1
	row.eligible += int(event.eligible)
	row.replaced += int(event.replaced)
	row.changed_orders += int(control.actions != candidate.actions)
	row.reasons[event.reason] = row.reasons.get(event.reason, 0) + 1
	if flag == "joint_edits":
		row.selected = row.get("selected", 0) + int(event.selected)
	else:
		row.worst_for_selected = row.get("worst_for_selected", 0) + int(event.worst_for_selected)
	var changed: bool = control.diagnostics.best_worst_case_score != candidate.diagnostics.best_worst_case_score
	row.changed_worst_score = row.get("changed_worst_score", 0) + int(changed)
	var ranked := func(plan): return plan.actions
	var same: bool = (control.diagnostics.ranked_results.map(ranked)
		== candidate.diagnostics.ranked_results.map(ranked))
	row.changed_ranked_orders = row.get("changed_ranked_orders", 0) + int(not same)


func _matches(result: Dictionary, turn: Dictionary, group: String) -> bool:
	return result.valid and JSON.parse_string(JSON.stringify(result.actions)) == turn[group + "_actions"] \
		and result.diagnostics.simulations_run == turn[group + "_search_simulations"] \
		and is_equal_approx(result.diagnostics.best_worst_case_score, turn[group + "_worst_case_score"])
