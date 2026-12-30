extends Node
## Isolated local evaluator. The public rehearsal always uses a different identity and cap.
const Targets = preload("res://tools/tactical_targets.gd")
const Tactical = preload("res://tools/tactical_six.gd")
const Dev = preload("res://tools/full_game_dev.gd")
const Planner = preload("res://src/battle/ai/interruptible_planner.gd")
const Arena = preload("res://src/battle/arena_playtest_scenario.gd")
const Rules = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const SIDES := ["terran", "zerg"]
const IDENTITY := {"benchmark": "decisive_full_game", "map_profile": "economy_transfer_v1", "arena_suite_version": 1}
const COMMAND_IDENTITY := {"benchmark": "decisive_full_game", "map_profile": "economy_command_v1", "arena_suite_version": 2}
const GENERATED := {"benchmark": "learning_tactical_command", "map_profile": "tactical_generated_v1", "arena_suite_version": 1}
const COMPARISON := "proposal_comparison_v1"
const SELF_PLAY := "tactical_self_play_v1"
const FAMILIES := ["central", "flanks", "expansion"]
const CAP := 60
var definitions := []


func _ready() -> void:
	definitions = preload("res://tools/arena_resources.gd").unit_definitions()
	get_tree().quit(_main())


func _main() -> int:
	var args := OS.get_cmdline_user_args()
	if args.size() != 2 or FileAccess.file_exists(args[1]):
		return 1
	var request = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	if not request is Dictionary:
		return 1
	var result := evaluate(request, args[1])
	if result.is_empty():
		return 1
	return 0 if _save(args[1], result) else 1


func _save(path: String, result: Dictionary) -> bool:
	if FileAccess.file_exists(path):
		return false
	var output := FileAccess.open(path, FileAccess.WRITE)
	if not output:
		return false
	var stored := output.store_string(JSON.stringify(result))
	output.close()
	return stored


func evaluate(request: Dictionary, output_path := "") -> Dictionary:
	var self_play: bool = request.get("map_profile") == SELF_PLAY
	var comparison: bool = request.get("map_profile") == COMPARISON
	var generated: bool = comparison or self_play or request.get("map_profile") == GENERATED.map_profile
	var tactical: bool = generated or request.get("map_profile") == Tactical.IDENTITY.map_profile
	var command := request.has("map_profile")
	if command:
		if not tactical and request.map_profile != COMMAND_IDENTITY.map_profile:
			return {}
		request = request.duplicate()
		request.erase("map_profile")
	var roster := {}
	for profile in ["balanced", Arena.SENTINEL]:
		roster[profile] = {"identity": Arena.policy_identity(profile),
			"settings": Arena.search_settings(profile, "handwritten")}
	var result := {"suite": (COMMAND_IDENTITY if command else IDENTITY).duplicate(), "roster": roster, "cap": CAP}
	if tactical:
		result.suite = (GENERATED if generated else Tactical.IDENTITY).duplicate()
	if self_play:
		result.suite.map_profile = SELF_PLAY
		roster.erase("balanced")
	if comparison:
		const Value = preload("res://src/battle/ai/position_value.gd")
		if request.has("reply"):
			if not request.reply is Dictionary:
				return {}
			var shared_policy := not Arena.Proposal.resolve_checkpoint(request.reply).is_empty()
			if not shared_policy and Value.load_reply(request.reply).is_empty():
				return {}
			if request.mode == "identity":
				return request.reply
			if shared_policy != (request.get("ablation") == "F"):
				return {}
			if shared_policy and (not request.get("checkpoint") is Dictionary or request.reply.sha256 != request.checkpoint.sha256):
				return {}
		if request.has("value"):
			if not request.value is Dictionary:
				return {}
			var value_model := Value.load_checkpoint(request.value)
			if value_model.is_empty():
				return {}
			if request.mode == "identity":
				return request.value
			if (request.get("ablation") == "G") != (value_model.format == Value.Neural.MAP):
				return {}
			if (request.get("ablation") in ["E", "F"]) != (value_model.format == Value.Neural.FULL):
				return {}
			if (request.get("ablation") in ["C", "D"]) != (value_model.format == Value.Neural.FORMAT):
				return {}
		if not request.get("checkpoint") is Dictionary:
			return {}
		var checkpoint := Arena.Proposal.resolve_checkpoint(request.checkpoint)
		if checkpoint.is_empty():
			return {}
		if request.get("mode") == "identity":
			return checkpoint
		result.suite.map_profile = COMPARISON
		roster.erase("balanced")
		roster.learned = roster[Arena.SENTINEL].duplicate(true)
		roster.learned.settings.proposal_checkpoint = checkpoint
		request.erase("checkpoint")
		if request.has("control"):
			if not request.control is Dictionary:
				return {}
			var control := Arena.Proposal.resolve_checkpoint(request.control)
			if control.is_empty():
				return {}
			roster[Arena.SENTINEL].settings.proposal_checkpoint = control
			request.erase("control")
		var baseline = roster[Arena.SENTINEL].settings.get("proposal_checkpoint")
		if request.has("reply") != (request.get("ablation") in ["D", "F"]):
			return {}
		if request.has("reply"):
			roster.learned.settings.reply_checkpoint = request.reply
			request.erase("reply")
		if request.has("ablation"):
			if request.ablation not in ["A", "B", "C", "D", "E", "F", "G"] or request.has("value") != (request.ablation != "A"):
				return {}
			if not baseline is Dictionary or baseline.sha256 == checkpoint.sha256:
				return {}
			roster.learned.ablation = request.ablation
			request.erase("ablation")
		if request.has("value"):
			if not roster.learned.has("ablation") and baseline != checkpoint:
				return {}
			roster.learned.settings.value_checkpoint = request.value
			request.erase("value")
	if request == {"mode": "identity"}:
		return result
	if request.get("mode") not in ["play", "replay", "rehearse", "recheck"]:
		return {}
	var replay: bool = request.mode in ["replay", "recheck"]
	var public_fixture: bool = request.mode in ["rehearse", "recheck"]
	var deployment: Dictionary = {}
	if generated:
		if not request.get("deployment") is Dictionary:
			return {}
		deployment = request.deployment
		request.erase("deployment")
	if request.size() != (3 if replay else 2) or not Dev._bounded(request.get("seed"), 2147483647):
		return {}
	var number := int(request.seed)
	if tactical:
		if not generated and number > Tactical.FAMILIES.size():
			return {}
		if public_fixture:
			result.suite.map_profile = "tactical_generated_fixture" if generated else "tactical_six_fixture"
			if self_play:
				result.suite.map_profile = "tactical_self_play_fixture"
			if comparison:
				result.suite.map_profile = "proposal_comparison_fixture"
			result.cap = 1
	elif public_fixture:
		if number not in [102, 104]:
			return {}
		result.suite.map_profile = "public_command_rehearsal" if command else "public_rehearsal"
		result.cap = 1 if number == 102 else 3
	if replay and (not request.get("record") is Dictionary or not request.record.get("games") is Array or request.record.games.size() != 2):
		return {}
	if generated:
		if not deployment.get("cells") is Array or deployment.cells.size() != 3:
			return {}
		result.initial = Tactical.from_cells(deployment.cells)
		result.pool = deployment.pool
		result.family = deployment.family
		result.geometry_sha256 = deployment.geometry_sha256
	else:
		result.initial = Tactical.opening(number) if tactical else opening(number, command)
		result.family = Tactical.FAMILIES[number - 1] if tactical else FAMILIES[number % 3]
	if result.initial.is_empty():
		return {}
	result.seed = number
	result.games = []
	for index in 2:
		var saved = request.record.games[index] if replay else {}
		if replay and (not saved is Dictionary or not saved.get("history") is Array):
			return {}
		var game := play_game(result, index, saved)
		if game.is_empty():
			return {}
		result.games.append(game)
		# Preserve the first seat before planning the return game. Only complete pairs can replay.
		if tactical and not replay and index == 0 and not output_path.is_empty():
			if not _save(output_path + ".first-game", result):
				return {}
	if replay:
		return {"verified": true} if Dev._wire(result) == request.record else {}
	return result


func opening(number: int, command := false) -> Dictionary:
	# Reuse only the scenario's unit definitions and stockpile schema. Replace
	# every location and every economic tile.
	var state := Dev.opening(1 if number % 2 else 2)
	var entropy := str(number).sha256_buffer()
	var cells := [
		[4, -int(entropy[0] % 3)], [1 + entropy[1] % 2, -int(entropy[2] % 3)],
		[3, 1 + entropy[3] % 2], [3, -int(entropy[4] % 3)],
		[-1 - entropy[5] % 2, entropy[6] % 3], [-3, entropy[7] % 3],
	]
	for group in state.groups:
		for unit in group.units:
			unit.cell = cells[unit.unit_id - 1]
	var extras: Array = [
		[[0, 0], [0, 1], [0, -1], [1, 1]],
		[[0, 4], [1, -4], [-1, 4], [0, -4]],
		[[4, -5], [5, -4], [-2, 5], [-1, 5]],
	][number % 3]
	var tiles := {}
	for index in 7:
		var cell: Array = ([cells[2], cells[3], cells[5]] + extras)[index]
		var people := index % 2 == 0
		var amount := 10 if people else 20
		tiles["%d,%d" % cell] = {"resource_type": "people" if people else "crystal",
			"amount": amount, "max_amount": amount}
	state.tile_resources = tiles
	if command:
		Rules.ensure_command_hexes(state, "terran", "zerg")
	for check in [[4, "mine_crystal"], [3, "recruit_people"], [6, "consume"],
			[1, "spawn_scout"], [6, "spawn_fester_zergling"]]:
		var available := false
		for action in PureStateLegalActions.get_legal_actions(state, check[0]):
			if action.action_key == check[1]:
				available = true
		if available != (not check[1].begins_with("spawn") or number % 2 == 0):
			return {}
	return state


func play_game(pair: Dictionary, challenger: int, saved: Dictionary) -> Dictionary:
	var planners := [Planner.new(), Planner.new()]
	var auditors := [GameplayAI.new(), GameplayAI.new()]
	var world: Dictionary = pair.initial.duplicate(true)
	var game := {"challenger_group": SIDES[challenger], "champion_group": SIDES[1 - challenger],
		"status": "turn_limit", "winner_group": "", "termination_reason": "turn_limit", "history": []}
	var match_id := str(pair.seed)
	var commands: Dictionary = world.get("command_hexes", {})
	for turn in range(1, pair.cap + 1):
		var choices := []
		var orders := {}
		var row := {"turn": turn, "state_before": world, "decision_times_ms": {}, "work": {},
			"command_hex_capture_completed": {"terran": false, "zerg": false}, "views": {}, "feedback": {}}
		var training: bool = pair.suite.map_profile in [SELF_PLAY, "tactical_self_play_fixture"]
		var comparison: bool = pair.roster.has("learned")
		if training or comparison:
			row.inputs = {}
			row.proposals = {}
			if comparison and pair.roster[Arena.SENTINEL].settings.has("proposal_checkpoint"):
				row.models = {}
		for index in 2:
			var side: String = SIDES[index]
			var sentinel: bool = index == challenger or not pair.roster.has("balanced")
			var settings: Dictionary = pair.roster[Arena.SENTINEL if sentinel else "balanced"].settings
			if comparison and index == challenger:
				settings = pair.roster.learned.settings
			var choice: Dictionary
			if saved.is_empty():
				var start := Time.get_ticks_usec()
				var planner: Planner = planners[index]
				planner.start(world, match_id, turn, side, SIDES[1-index], settings, Arena.EXPERT_MS)
				while not planner.is_finished() and Time.get_ticks_usec() - start < (Arena.EXPERT_MS - 10) * 1000:
					OS.delay_usec(200)
				choice = planner.commit(match_id, turn)
				row.decision_times_ms[side] = (Time.get_ticks_usec() - start) / 1000.0
				if not choice.get("valid", false) or choice.budget_ms != Arena.EXPERT_MS:
					return {}
				var total: int = choice.diagnostics.get("simulations_run", 0)
				var depth: Dictionary = choice.diagnostics.get("depth", {})
				row.work[side] = {"effective_settings": choice.settings,
					"interrupted": choice.completed_stage < 2 or depth.get("stop") == "deadline",
					"refinement_stop": depth.get("stop", ""), "deadline_poll": depth.get("deadline_poll", 0),
					"completed_stage": choice.completed_stage, "completed_usec": choice.completed_usec,
					"root_simulations": choice.diagnostics.get("base_simulations", total), "simulations": total}
			else:
				if saved.history.size() < turn or not saved.history[turn-1] is Dictionary:
					return {}
				var entry: Dictionary = saved.history[turn-1]
				choice = {"observation": auditors[index].observe(world, match_id, turn, side, settings),
					"settings": settings, "actions": entry[side + "_actions"]}
				row.decision_times_ms[side] = entry.decision_times_ms[side]
				row.work[side] = entry.work[side]
			var ms: float = row.decision_times_ms[side]
			var view: Dictionary = choice.observation
			if view.get("command_hexes", {}) != commands:
				return {}
			var legal = Dev._legal_orders(view, side, choice.actions)
			if legal == null or not is_finite(ms) or ms <= 0 or ms > Arena.EXPERT_MS \
					or not Dev._valid_work(row.work[side], ms, view, side, legal) \
					or not _published(row.work[side], settings):
				return {}
			for action in legal:
				if not ServerTurnExecutor.validate_action(world, action, side).valid:
					return {}
			orders[side] = legal
			row.views[side] = view
			row[side + "_actions"] = legal
			row[side + "_search_simulations"] = int(row.work[side].simulations)
			# A failed follow-up leaves a legal root available to live play.
			# Value comparisons require the published refinement on both seats.
			if comparison and row.work[side].completed_stage < 2 and (
					pair.roster.learned.has("ablation") or pair.roster.learned.settings.has("value_checkpoint")):
				return {}
			if comparison and row.work[side].completed_stage == 0:
				return {}
			if (training or comparison) and not Targets.capture(row, side, SIDES[1-index], choice,
					{} if saved.is_empty() else saved.history[turn-1]):
				return {}
			choices.append(choice)
		var simulation_start := Time.get_ticks_usec()
		var resolved := PureStateSimulator.simulate_turn(world, orders)
		if pair.has("geometry_sha256"):
			row.simulation_usec = Time.get_ticks_usec() - simulation_start if saved.is_empty() else saved.history[turn-1].get("simulation_usec")
			if not Dev._bounded(row.simulation_usec, 2147483647):
				return {}
		var outcome: Dictionary
		if not commands.is_empty():
			if resolved.next_state.get("command_hexes") != commands or resolved.capture.is_empty():
				return {}
			row.command_hex_capture_completed = resolved.capture.completed
			outcome = resolved.outcome
		else:
			if not resolved.capture.is_empty() or resolved.next_state.has("command_hexes"):
				return {}
			outcome = Rules.elimination_outcome(resolved.next_state, "terran", "zerg")
		for index in 2:
			row.feedback[SIDES[index]] = planners[index].deliver_feedback(choices[index], resolved) if saved.is_empty() \
				else PureStateGameRollout.deliver_feedback(auditors[index], choices[index], resolved)
		world = resolved.next_state
		row.state_after = world
		row.alive_after = Rules.alive_counts(world, "terran", "zerg")
		game.history.append(row)
		if outcome.get("termination_reason", "") != "":
			game.status = "terminal"
			game.winner_group = outcome.winner
			game.termination_reason = outcome.termination_reason
			break
	return game


func _published(work: Dictionary, settings: Dictionary) -> bool:
	var expected := settings.duplicate(true)
	var sentinel: bool = settings.get("vanguard_depth", false)
	if not sentinel and work.completed_stage == 1:
		expected.own_max_plans = 2
		expected.opponent_max_plans = 2
		if work.root_simulations > 4:
			return false
	if not work.get("effective_settings") is Dictionary or Dev._wire(work.effective_settings) != Dev._wire(expected):
		return false
	var stop = work.get("refinement_stop")
	if sentinel and work.completed_stage == 2:
		if stop not in ["deadline", "complete", "no_contest"]:
			return false
	elif stop != "" or work.simulations != work.root_simulations:
		return false
	if work.get("interrupted") != (work.completed_stage < 2 or stop == "deadline"):
		return false
	if stop == "deadline":
		return work.completed_usec >= Arena.REFINEMENT_MS * 1000 and Dev._bounded(work.get("deadline_poll"), 2147483647)
	return work.get("deadline_poll") == 0
