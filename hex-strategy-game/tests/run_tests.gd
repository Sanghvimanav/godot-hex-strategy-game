extends Node
## Test runner: runs all test modules and exits with 0 on success, 1 on failure.
## Run with: godot --headless --path hex-strategy-game res://tests/test_runner.tscn

var _fail_count: int = 0
var _pass_count: int = 0

func _ready() -> void:
	print("Running tests...")
	var TestActions = load("res://tests/test_actions.gd") as GDScript
	var TestHexGrid = load("res://tests/test_hex_grid.gd") as GDScript
	var TestEventBus = load("res://tests/test_event_bus.gd") as GDScript
	var TestPlayerTurnView = load("res://tests/test_player_turn_view.gd") as GDScript
	var TestTurnExecutionCore = load("res://tests/test_turn_execution_core.gd") as GDScript
	var TestPureStateSimulator = load("res://tests/test_pure_state_simulator.gd") as GDScript
	var TestPureStateReplayV1 = load("res://tests/test_pure_state_replay_v1.gd") as GDScript
	var TestPureStateLegalActions = load("res://tests/test_pure_state_legal_actions.gd") as GDScript
	var TestPureStatePlans = load("res://tests/test_pure_state_plans.gd") as GDScript
	var TestPureStatePlanIntents = load("res://tests/test_pure_state_plan_intents.gd") as GDScript
	var TestPureStateEvaluator = load("res://tests/test_pure_state_evaluator.gd") as GDScript
	var TestPureStateOneTurnSearch = load("res://tests/test_pure_state_one_turn_search.gd") as GDScript
	var TestOneTurnSearchBaselines = load("res://tests/test_one_turn_search_baselines.gd") as GDScript
	var TestTerranPosition = load("res://tests/test_terran_position.gd") as GDScript
	var TestTerranGuard = load("res://tests/test_terran_guard.gd") as GDScript
	var TestForecastFire = load("res://tests/test_forecast_fire.gd") as GDScript
	var TestSecureEntry = load("res://tests/test_secure_entry.gd") as GDScript
	var TestLeadShot = load("res://tests/test_lead_shot.gd") as GDScript
	var TestSpreadOut = load("res://tests/test_spread_out.gd") as GDScript
	var TestSafeExit = load("res://tests/test_safe_exit.gd") as GDScript
	var TestSupportedHold = load("res://tests/test_supported_hold.gd") as GDScript
	var TestCoverFire = load("res://tests/test_cover_fire.gd") as GDScript
	var TestFastIntercept = load("res://tests/test_fast_intercept.gd") as GDScript
	var TestFogGuard = load("res://tests/test_fog_guard.gd") as GDScript
	var TestVaryPaths = load("res://tests/test_vary_paths.gd") as GDScript
	var TestGameplayAI = load("res://tests/test_gameplay_ai.gd") as GDScript
	var TestOpponentConditionedCounters = load("res://tests/test_opponent_conditioned_counters.gd") as GDScript
	var TestOpponentResponseRetreat = load("res://tests/test_opponent_response_retreat.gd") as GDScript
	var TestFullGameDev = load("res://tests/test_full_game_dev.gd") as GDScript
	var TestPureStateGameRollout = load("res://tests/test_pure_state_game_rollout.gd") as GDScript
	var TestPureStateCommandHexRules = load("res://tests/test_pure_state_command_hex_rules.gd") as GDScript
	var TestPureStateGameRolloutBudgetMatrix = load("res://tests/test_pure_state_game_rollout_budget_matrix.gd") as GDScript
	var TestPureStateTrainingData = load("res://tests/test_pure_state_training_data.gd") as GDScript
	var TestPureStateSelfPlaySuite = load("res://tests/test_pure_state_self_play_suite.gd") as GDScript
	var TestPureStateSelfPlayDiversity = load("res://tests/test_pure_state_self_play_diversity.gd") as GDScript
	var TestPureStateArena = load("res://tests/test_pure_state_arena.gd") as GDScript
	var TestArenaPlaytest = load("res://tests/test_arena_playtest.gd") as GDScript
	var TestDeterministicShard = load("res://tests/test_deterministic_shard.gd") as GDScript
	var TestPureStateCounterfactualBenchmark = load("res://tests/test_pure_state_counterfactual_benchmark.gd") as GDScript
	var TestPureStateCounterfactualAnswerKey = load("res://tests/test_pure_state_counterfactual_answer_key.gd") as GDScript
	var TestPureStateCandidateOracleRecall = load("res://tests/test_pure_state_candidate_oracle_recall.gd") as GDScript
	var TestServerTurnExecutor = load("res://tests/test_server_turn_executor.gd") as GDScript
	var TestUnifiedPipeline = load("res://tests/test_unified_pipeline.gd") as GDScript
	var TestStunEffects = load("res://tests/test_stun_effects.gd") as GDScript
	var TestReplayRestore = load("res://tests/test_replay_restore.gd") as GDScript
	var TestLlmPlanning = load("res://tests/test_llm_planning.gd") as GDScript
	var TestLlmLearningsIngest = load("res://tests/test_llm_learnings_ingest.gd") as GDScript
	var TestLlmPlanningRecentTurns = load("res://tests/test_llm_planning_recent_turns.gd") as GDScript
	var TestLlmPostGame = load("res://tests/test_llm_post_game.gd") as GDScript
	var TestHeadlessPlanningHarness = load("res://tests/test_headless_planning_harness.gd") as GDScript

	if not TestActions.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestHexGrid.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestEventBus.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPlayerTurnView.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestTurnExecutionCore.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateSimulator.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateReplayV1.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateLegalActions.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStatePlans.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStatePlanIntents.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateEvaluator.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateOneTurnSearch.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestOneTurnSearchBaselines.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	_run_vanguard_checks()
	if not TestTerranPosition.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestTerranGuard.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestForecastFire.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestSecureEntry.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestLeadShot.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestSpreadOut.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestSafeExit.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestSupportedHold.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestCoverFire.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestFastIntercept.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestFogGuard.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestVaryPaths.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestGameplayAI.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestOpponentConditionedCounters.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestOpponentResponseRetreat.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestFullGameDev.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateGameRollout.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateCommandHexRules.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateGameRolloutBudgetMatrix.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateTrainingData.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateSelfPlaySuite.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateSelfPlayDiversity.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateArena.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestArenaPlaytest.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestDeterministicShard.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateCounterfactualBenchmark.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateCounterfactualAnswerKey.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestPureStateCandidateOracleRecall.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not await TestServerTurnExecutor.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestUnifiedPipeline.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestStunEffects.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not await load("res://tests/test_turn_playback.gd").run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not await load("res://tests/test_recorded_replay.gd").run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not await TestReplayRestore.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestLlmPlanning.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestLlmLearningsIngest.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestLlmPlanningRecentTurns.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestLlmPostGame.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1
	if not TestHeadlessPlanningHarness.run_all(self):
		_fail_count += 1
	else:
		_pass_count += 1

	print("")
	print("Result: %d passed, %d failed" % [_pass_count, _fail_count])
	var exit_code := 1 if _fail_count > 0 else 0
	# Delay quit so output is flushed
	await get_tree().create_timer(0.1).timeout
	get_tree().quit(exit_code)

func _run_vanguard_checks() -> void:
	# Retain the same resources as Arena during deadline-sensitive checks.
	var definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	if definitions.is_empty() or definitions.has(null):
		_fail("Missing Vanguard unit definitions")
		_fail_count += 1
		return
	for suite in [
			preload("res://tests/test_pure_state_opponent_response_search.gd"),
			preload("res://tests/test_race_shot.gd"),
			preload("res://tests/test_vanguard_depth.gd"),
			preload("res://tests/test_vanguard_combined.gd"),
			preload("res://tests/test_defensive_threat.gd"),
			preload("res://tests/test_coordinated_plans.gd"),
			preload("res://tests/test_stage_support.gd"),
			preload("res://tests/test_hidden_memory.gd"),
			preload("res://tests/test_confirmed_losses.gd"),
			preload("res://tests/test_hidden_fire.gd"),
			preload("res://tests/test_hidden_home.gd"),
			preload("res://tests/test_tactical_trade.gd"),
			preload("res://tests/test_tactical_puzzles.gd"),
			preload("res://tests/test_tactical_pairs.gd"),
	]:
		if suite.run_all(self):
			_pass_count += 1
		else:
			_fail_count += 1


func _log(msg: String) -> void:
	print("  %s" % msg)

func _pass(msg: String) -> void:
	print("  [PASS] %s" % msg)

func _fail(msg: String) -> void:
	print("  [FAIL] %s" % msg)