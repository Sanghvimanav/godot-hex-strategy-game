extends "res://tools/economy_transfer.gd"
## Training-only fixed-work comparison. Never invoke from the evaluation suite.
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")


func evaluate(request: Dictionary, _output_path := "") -> Dictionary:
	if request.get("arm") not in ["reference", "explore", "narrow"]:
		return {}
	var fixture: bool = request.get("fixture") == true
	var world := Tactical.opening(1) if fixture else Tactical.from_cells(request.cells)
	if world.is_empty():
		return {}
	var settings := Arena.search_settings(Arena.SENTINEL, "handwritten")
	settings.vanguard_depth = false
	if request.arm == "narrow":
		settings = GameplayAI.handwritten_settings(8, 2, 8, 2)
		settings.hidden_memory = true
		settings.confirmed_losses = true
	var seats := [GameplayAI.new(), GameplayAI.new()]
	var result := {"initial": world, "settings": settings, "request": request,
		"history": [], "termination": "turn_limit",
		"outcome": {"winner": "", "draw": false, "termination_reason": "turn_limit"}}
	for turn in range(1, 2 if fixture else CAP + 1):
		var orders := {}
		var choices := []
		var row := {}
		for i in 2:
			var side: String = SIDES[i]
			var started := Time.get_ticks_msec()
			var choice: Dictionary = seats[i].plan_turn(world, "generation", turn, side, SIDES[1-i], settings)
			if not choice.valid or Time.get_ticks_msec() - started > Arena.EXPERT_MS:
				return {}
			var view: Dictionary = choice.observation
			var target = Dev._legal_orders(view, side, choice.actions)
			if target == null:
				return {}
			var played = target
			if request.arm == "explore":
				# Partial worst-case scores are upper bounds. Keep the original prefix.
				var ranked: Array = choice.diagnostics.ranked_results.slice(0, 3)
				var complete := ranked.filter(func(item): return not item.pruned)
				if complete.is_empty() or complete[0].actions != target:
					return {}
				var selection := PureStatePolicyExploration.select_result({"ranked_results": complete},
					view, side, "explore", 1 if fixture else int(request.seed))
				played = Dev._legal_orders(view, side, selection.actions)
				if played == null:
					return {}
			for action in target + played:
				if not ServerTurnExecutor.validate_action(world, action, side).valid:
					return {}
			row[side] = {"state": view, "inputs": Inputs.from_view(view),
				"target": target, "played": played, "simulations": choice.diagnostics.simulations_run}
			orders[side] = played
			choices.append(choice)
		var resolved := PureStateSimulator.simulate_turn(world, orders)
		for i in 2:
			PureStateGameRollout.deliver_feedback(seats[i], choices[i], resolved)
		world = resolved.next_state
		row.after = PureStateHash.hash_state(world)
		result.history.append(row)
		if resolved.outcome.get("termination_reason", "") != "":
			result.termination = resolved.outcome.termination_reason
			result.outcome = resolved.outcome
			break
	result.format = "tactical_generation_v2"
	result.game_id = "%s:%d" % [request.arm, 1 if fixture else int(request.seed)]
	result.generator_sha256 = FileAccess.get_sha256("res://tools/phase1_generation.gd")
	result.rules_sha256 = FileAccess.get_sha256("res://src/simulation/pure_state_command_hex_rules.gd")
	result.turns = result.history.size()
	result.final_sha256 = PureStateHash.hash_state(world)
	return result
