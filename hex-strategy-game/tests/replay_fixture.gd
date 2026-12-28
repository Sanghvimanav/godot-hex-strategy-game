extends Node
## Generate tiny Arena recordings in the caller's temporary directory only.

func _ready() -> void:
	var definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	assert(not definitions.is_empty())
	var world := preload("res://tests/test_gameplay_ai.gd")._one_hp_zergling_vs_marine_state()
	PureStateCommandHexRules.ensure_command_hexes(world, "terran", "zerg")
	var decision := GameplayAI.new().plan_turn(world, "fixture", 1, "zerg", "terran", PureStateArenaSuite.agent_settings("fast"))
	var other := PureStateLegalActions.get_legal_actions(decision.observation, 1).filter(func(a): return a != decision.actions[0])
	_write("changed", world, decision, [other.front()])
	_write("current", world, decision, decision.actions)
	var units := preload("res://tests/test_gameplay_ai.gd")
	var alternate := world.duplicate(true)
	alternate.groups[0].units[0] = units._make_unit(1, "res://src/unit/definitions/marine.tres", Vector2i(-1, 0))
	alternate.groups[1].units[0].health = 1
	alternate.groups[1].units.append(units._make_unit(3, "res://src/unit/definitions/marine.tres", Vector2i(4, 0)))
	var rest_orders := preload("res://src/battle/ai/interruptible_planner.gd")
	_write("compare", alternate, GameplayAI.new().plan_turn(alternate, "compare", 1, "zerg", "terran",
			PureStateArenaSuite.agent_settings("fast")), rest_orders.rest_orders(alternate, "zerg"),
			rest_orders.rest_orders(alternate, "terran"))
	# Two explosions eliminate both armies. Only one suicide attacker was
	# visible to the single spotter, which also dies in resolution.
	var path := "res://src/unit/definitions/baneling.tres"
	world.groups[1].units = [units._make_unit(2, path, Vector2i(-1, 0)), units._make_unit(3, path, Vector2i(4, 0))]
	var explosions := []
	for id in [2, 3]:
		explosions.append(PureStateLegalActions.get_legal_actions(world, id).filter(func(a): return a.action_key == "explode").front())
	decision = GameplayAI.new().plan_turn(world, "legacy", 1, "zerg", "terran", PureStateArenaSuite.agent_settings("fast"))
	var rest := preload("res://src/battle/ai/interruptible_planner.gd").rest_orders(decision.observation, "zerg")
	_write("legacy", world, decision, rest, explosions)
	get_tree().quit()


func _write(id: String, state: Dictionary, plan: Dictionary, orders: Array, human := []) -> void:
	var submitted := {"terran": human, "zerg": orders}
	var result := PureStateSimulator.simulate_turn(state, submitted)
	var turn := {
		"turn": 1, "state_before": state, "state_after": result.next_state,
		"human_actions": human, "ai_actions": orders, "submitted_actions": submitted,
		"ai_variant": "handwritten", "ai_policy": plan.policy, "ai_evaluator": plan.evaluator,
		"ai_observation": ArenaPlaytestData.observation_evidence(plan.observation, result.recording.died_ids),
		"ai_settings": plan.settings, "ai_diagnostics": plan.diagnostics,
	}
	var outcome := ArenaPlaytestController.match_decision(result.next_state, 1, 1)
	var artifacts := ArenaPlaytestData.build_artifacts(id, "terran", "zerg", {"max_turns": 1, "policy_revision": ArenaPlaytestData.policy_revision()},
			[turn], result.next_state, outcome.status, outcome.winner, outcome.termination_reason)
	if id == "compare":
		# Reload twice. A Challenger kills unit 2 on turn one.
		var second := turn.duplicate(true)
		second.state_before = result.next_state
		second.turn = 2
		second.erase("ai_observation")
		second.state_after = PureStateSimulator.simulate_turn(second.state_before, submitted).next_state
		artifacts.trace.turns.append(second)
		artifacts.trace.turns_played = 2
		artifacts.trace.source.max_turns = 2
		artifacts.trace.final_state = second.state_after
		artifacts.trace.source.erase("policy_revision")
	if id == "legacy":
		assert(result.next_state.turn_outcome.draw)
		artifacts.trace.erase("draw")
		artifacts.trace.source.erase("policy_revision")
		artifacts.trace.final_state.erase("turn_outcome")
		artifacts.trace.turns[0].state_after.erase("turn_outcome")
	var path := OS.get_cmdline_user_args()[0].path_join(id)
	if id == "compare":
		path = path.get_base_dir().get_base_dir().path_join(id)
	DirAccess.make_dir_recursive_absolute(path)
	FileAccess.open(path.path_join("trace.json"), FileAccess.WRITE).store_string(JSON.stringify(artifacts.trace))
