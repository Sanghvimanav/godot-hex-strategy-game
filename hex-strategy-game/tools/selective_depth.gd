extends Node
## T10. Replay the two development fixtures with a scripted second turn.
const Fixtures = preload("res://tests/test_gameplay_ai.gd")


const REPLAY_TURN_CAP := 8
var replay_turns := 0


func _ready() -> void:
	var definitions := []
	for file in DirAccess.get_files_at("res://src/unit/definitions"):
		if file.ends_with(".tres"):
			definitions.append(load("res://src/unit/definitions/" + file))
	for fixture in ["forced", "race"]:
		for selective in [false, true]:
			var replay := _run(fixture, selective)
			if replay.is_empty():
				get_tree().quit(1)
				return
			print("T10 ", JSON.stringify(replay))
	get_tree().quit(0 if replay_turns == REPLAY_TURN_CAP else 1)


func _run(fixture: String, selective: bool) -> Dictionary:
	# Reserve both scripted turns before either simulator call.
	if replay_turns + 2 > REPLAY_TURN_CAP:
		return {}
	replay_turns += 2
	var world := Fixtures.forced_threat() if fixture == "forced" else Fixtures.capture_race()
	var settings := GameplayAI.handwritten_settings(8, 4, 8, 4 if selective else 8)
	settings.selective_depth = selective
	var decisions := {}
	var orders := {}
	for side in ["zerg", "terran"]:
		var enemy := "terran" if side == "zerg" else "zerg"
		var start := Time.get_ticks_usec()
		var decision := GameplayAI.new().plan_turn(world, fixture, 1, side, enemy, settings)
		var elapsed := Time.get_ticks_usec() - start
		var d: Dictionary = decision.diagnostics
		if not decision.valid or d.simulations_run > 32:
			return {}
		orders[side] = decision.actions
		var score: Dictionary = d.best_worst_evaluation_breakdown
		decisions[side] = {
			"us": elapsed, "late": elapsed > 5000000,
			"simulations": d.simulations_run, "depth": d.selective_depth,
			"complete_rows": d.own_candidates_considered - d.pruned_candidates,
			"worst_terminal": score.terminal, "worst_draw": score.draw,
			"worst_score": score.total,
		}
	var first := PureStateSimulator.simulate_turn(world, orders)
	if not first.next_state.get("turn_outcome", {}).is_empty():
		return {}
	# Each spire repeats its legal shot at the other tower. Both marines wait.
	var second := {"zerg": [], "terran": []}
	if fixture == "forced":
		for i in range(2):
			var target: Array = world.groups[1 - i].units[0].cell
			for action in PureStateLegalActions.get_legal_actions(first.next_state, i + 1):
				if action.action_key == "attack_spire" and action.end_point == target:
					second[world.groups[i].name].append(action)
					break
			if second[world.groups[i].name].is_empty():
				return {}
	var last := PureStateSimulator.simulate_turn(first.next_state, second)
	var outcome: Dictionary = last.next_state.get("turn_outcome", {})
	if outcome.is_empty():
		outcome = PureStateCommandHexRules.elimination_outcome(last.next_state, "zerg", "terran")
	return {
		"fixture": fixture, "selective": selective, "decisions": decisions,
		"turns": [orders, second], "outcome": outcome,
	}
