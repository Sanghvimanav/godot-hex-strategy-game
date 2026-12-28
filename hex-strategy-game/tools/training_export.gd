extends RefCounted
## Shared boundary for the two offline training exporters. Validate the full
## job set before applying shard filters or creating output files.


static func preflight(args: Dictionary, jobs: Array, seed_key: String, checkpoint := "") -> Dictionary:
	var seeds := []
	for job in jobs:
		seeds.append(job[seed_key])
	var python := OS.get_environment("PYTHON")
	var output := []
	var status := OS.execute(python if not python.is_empty() else "python3.11", [
		ProjectSettings.globalize_path("res://tools/training_export.py"),
		ProjectSettings.globalize_path(args.get("training-plan", "")),
		JSON.stringify(seeds), ProjectSettings.globalize_path(checkpoint) if checkpoint else "",
	], output, true)
	if status != 0:
		push_error("Training plan refused: %s" % str(output))
		return {}
	var receipt = JSON.parse_string(output[0])
	if not receipt is Dictionary:
		return {}
	if args.has("dry-run"):
		print(JSON.stringify({
			"dry_run": true, "games": jobs.size(), "incremental_usd": 0,
			"local_workers": 1, "calibration_game_limit": 4,
			"aggregate_seconds_limit": 600, "authorization_required": true,
			"games_per_hour": null, "usable_rows_per_hour": null, "failures": null,
		}))
	return receipt


const Rules = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const Replay = preload("res://src/simulation/pure_state_replay_v1.gd")
const StateHash = preload("res://src/simulation/pure_state_hash.gd")
const Planner = preload("res://src/battle/ai/gameplay_ai.gd")


## Replay the privileged trace, but give the learner only each seat's observation.
## Rebuild memory from the beginning even for post-divergence supervision.
static func project(result: Dictionary, initial: Dictionary, rules: String) -> bool:
	if not result.valid:
		return false
	var trace: Dictionary = result.trace
	var groups: Array = trace.groups
	var rollout := trace.duplicate()
	rollout["history"] = trace.turns
	var replay := Replay.build_from_rollout(initial, groups[0], groups[1], rollout, rules)
	if not replay.get("result", {}).get("source_final_state_matches", false):
		return false
	trace["replay"] = replay
	if trace.termination_reason in ["turn_limit", "turn_limit_adjudication"]:
		result["labeled"] = false
		result["examples"] = []
		result["example_count"] = 0
		return true
	# ReplayV1 copies the declared winner. Only the hash-verified state is authoritative.
	var outcome: Dictionary = trace.final_state.get("turn_outcome", {})
	if trace.turns.is_empty():
		outcome = Rules.elimination_outcome(trace.final_state, groups[0], groups[1])
	if outcome.is_empty() or outcome.termination_reason != trace.termination_reason:
		return false
	if outcome.winner != trace.winner or outcome.winner != result.winner:
		return false
	for example in result.examples:
		if example.perspective_group not in groups or example.winner != outcome.winner:
			return false
		var expected := 0.0
		if outcome.winner != "":
			expected = 1.0 if example.perspective_group == outcome.winner else -1.0
		if example.outcome != expected:
			return false
	var seats := {groups[0]: Planner.new(), groups[1]: Planner.new()}
	var observations := []
	for index in range(trace.turns.size() + 1):
		var state: Dictionary = trace.final_state
		if index < trace.turns.size():
			state = trace.turns[index].state_before
			if StateHash.hash_state(state) != replay.turns[index].state_hash_before:
				return false
		var views := {}
		for group in groups:
			views[group] = seats[group].observe(state, trace.game_id, index + 1, group)
		observations.append(views)
	for example in result.examples:
		example["state"] = observations[example.turn_index][example.perspective_group]
		example["target_kind"] = "terminal_value"
	return true
