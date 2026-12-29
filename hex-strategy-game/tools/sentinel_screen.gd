extends Node
## Standalone Arena validation. No change to historical leagues or play defaults.

const Arena = preload("res://src/battle/arena_playtest_scenario.gd")
const SIDES := ["terran", "zerg"]
var definitions := []


func _ready() -> void:
	definitions = preload("res://tools/arena_resources.gd").unit_definitions()
	var args := OS.get_cmdline_user_args()
	if args.size() > 1 and args[0] == "inspect":
		print(JSON.stringify(inspect(args.slice(1))))
		get_tree().quit()
		return
	if args.size() == 1 and args[0] == "sample":
		var checks := {}
		for side in SIDES:
			var rival := "balanced" if side == "terran" else "predictive"
			var job := [1701, rival, side, Arena.SENTINEL]
			checks[side] = play(job, 1).replay
			var cutoff := play(job, 1, 1)
			var row: Dictionary = cutoff.turns[0][side]
			checks[side].cutoff = {"poll": row.poll, "stage": row.stage,
				"refinement": row.refinement, "original": cutoff.replay.original}
		print(JSON.stringify(checks))
		get_tree().quit()
		return
	if args.size() == 2 and args[0] in ["check", "authorized-run"] and run(args[1], args[0] == "check"):
		print("Screen complete")
		get_tree().quit()
		return
	get_tree().quit(1)


func inspect(seeds: Array) -> Dictionary:
	var roster := {}
	for side in SIDES:
		roster[side] = {}
		for profile in ["balanced", Arena.SENTINEL]:
			roster[side][profile] = {
				"settings": Arena.search_settings(profile, "handwritten"),
				"identity": Arena.policy_identity(profile)
			}
	var openings := {}
	var fixtures := []
	for value in seeds:
		var world: Dictionary = fixture(int(value)).initial_state
		openings[str(int(value))] = board_hash(world)
		for opponent in ["predictive", "rush", "retreat", "balanced"]:
			for side in SIDES:
				for arm in ["balanced", Arena.SENTINEL]:
					fixtures.append([int(value), opponent, side, arm])
	return {"roster": roster, "openings": openings, "fixtures": fixtures}


func fixture(s: int) -> Dictionary:
	var config: Dictionary = Arena.build(s, "terran", "balanced", "compact_v1", "fast").arena_playtest
	PureStateCommandHexRules.ensure_command_hexes(config.initial_state, "terran", "zerg")
	return config


func board_hash(world: Dictionary) -> String:
	var board := world.duplicate()
	board.erase("scenario_id")
	board.erase("arena_metadata")
	return PureStateHash.hash_state(board)


func play(job: Array, limit: int, sample_poll := -1) -> Dictionary:
	var config := fixture(job[0])
	var profiles := {}
	var seats := {}
	var reviewers := {}
	for side in SIDES:
		var profile: String = job[3] if job[2] == side else job[1]
		profiles[side] = profile
		var script = GameplayAI if profile in ["balanced", Arena.SENTINEL] else preload("res://tools/screen_specialist.gd")
		seats[side] = script.new()
		reviewers[side] = script.new()
	var world: Dictionary = config.initial_state
	var replay: Dictionary = fixture(job[0]).initial_state
	var checks := {"board": true, "legal": true, "original": true}
	var game := {"fixture": job, "family": config.base_scenario_id, "initial": board_hash(world),
		"turns": [], "replay": checks, "outcome": "unresolved"}
	for turn in range(1, mini(limit, config.max_turns) + 1):
		var decisions := {}
		var choices := {}
		for side in SIDES:
			var result := decide(seats[side], world, job[0], turn, side, profiles[side], sample_poll)
			if result.is_empty():
				return {}
			choices[side] = result.choice
			decisions[side] = result.row
		var resolved := resolve(world, decisions)
		for side in SIDES:
			decisions[side].feedback = PureStateGameRollout.deliver_feedback(seats[side], choices[side], resolved)
		world = resolved.next_state
		game.turns.append(decisions)
		# Independent seat memories. Reproduce the board using the recorded orders
		# even if the original policy now chooses a different legal continuation.
		var verified := resolve(replay, decisions)
		for side in SIDES:
			var original := decide(reviewers[side], replay, job[0], turn, side, profiles[side], decisions[side].poll)
			if original.is_empty():
				return {}
			original.row.feedback = PureStateGameRollout.deliver_feedback(reviewers[side], original.choice, verified)
			original.row.us = decisions[side].us
			if original.row != decisions[side] and checks.original:
				checks.original = false
				checks.divergence = [turn, side]
		replay = verified.next_state
		var state_hash := PureStateHash.hash_state(world)
		if world.is_empty() or state_hash != PureStateHash.hash_state(replay):
			checks.board = false
		var verdict := ArenaPlaytestController.match_decision(world, turn, config.max_turns)
		if verdict.status != "playing" or turn == limit or not checks.board or not checks.original:
			game.final = state_hash
			game.verdict = verdict
			if verdict.status == "terminal":
				game.outcome = "draw" if verdict.draw else ("win" if verdict.winner == job[2] else "loss")
			return game
	return {}


func resolve(world: Dictionary, decisions: Dictionary) -> Dictionary:
	return PureStateGameRollout.resolve_joint_turn(world, "terran", decisions.terran.orders, "zerg", decisions.zerg.orders)


func decide(seat: GameplayAI, world: Dictionary, s: int, turn: int, side: String, profile: String, replay_poll: int) -> Dictionary:
	var enemy := "terran" if side == "zerg" else "zerg"
	var scripted := profile not in ["balanced", Arena.SENTINEL]
	var settings := {"specialist": profile} if scripted else Arena.search_settings(profile, "handwritten")
	var start := Time.get_ticks_usec()
	var choice: Dictionary
	if profile == Arena.SENTINEL and replay_poll >= 0:
		# Rebuild this seat's memory and replay the observed stopping point.
		# The independent wall clock still bounds the entire replan.
		var observed := seat.observe(world, str(s), turn, side, settings)
		observed.turn_number = turn
		choice = GameplayAI.choose_actions(observed, side, enemy, settings)
		if choice.valid:
			choice.observation = observed
			choice = GameplayAI.refine_vanguard(choice, side, enemy, start, Callable(), replay_poll)
	else:
		choice = seat.plan_turn(world, str(s), turn, side, enemy, settings)
	var elapsed := Time.get_ticks_usec() - start
	if not choice.valid or elapsed > Arena.EXPERT_MS * 1000 or (not scripted and choice.settings != settings):
		return {}
	var view: Dictionary = seat.observe(world, str(s), turn, side) if scripted else choice.observation
	var used := {}
	for action in choice.actions:
		if used.has(action.unit_id) or not ServerTurnExecutor.validate_action(world, action, side).valid \
				or action not in PureStateLegalActions.get_legal_actions(view, action.unit_id):
			return {}
		used[action.unit_id] = true
	var work: Dictionary = choice.get("diagnostics", {})
	var depth: Dictionary = work.get("depth", {})
	var total := int(work.get("simulations_run", 0))
	var root := int(work.get("base_simulations", total))
	var extra := int(depth.get("total_simulations", 0))
	if root + extra != total or root > Arena.ROOT_SIMULATIONS:
		return {}
	var completed: int = depth.get("completed_rows", []).size()
	var row := {"profile": profile, "orders": choice.actions.duplicate(true), "us": elapsed,
		"root": root, "refinement": extra, "total": total, "stop": depth.get("stop", ""),
		"completed_rows": completed, "stage": 2 if completed else 1, "poll": depth.get("deadline_poll", 0)}
	return {"choice": choice, "row": row}


func run(folder: String, check_only: bool) -> bool:
	var plan: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(folder + "/plan.json"))
	var inspected := inspect(range(873000, 873008))
	var wire: Dictionary = JSON.parse_string(JSON.stringify(inspected))
	if plan.roster != wire.roster or plan.openings != wire.openings or plan.seeds != JSON.parse_string(JSON.stringify(range(873000, 873008))):
		push_error("Screen roster or openings changed")
		return false
	if check_only:
		return true
	var path := folder + "/games.jsonl"
	if FileAccess.file_exists(path) or FileAccess.file_exists(folder + "/launches"):
		return false
	var out := FileAccess.open(path, FileAccess.WRITE)
	var launches := FileAccess.open(folder + "/launches", FileAccess.WRITE)
	if not out or not launches:
		return false
	for job in inspected.fixtures:
		launches.store_8(1)
		launches.flush()
		if launches.get_error() != OK:
			return false
		var game := play(job, 100)
		if game.is_empty():
			push_error("Invalid or late decision in %s" % str(job))
			return false
		out.store_line(JSON.stringify(game))
		out.flush()
		if out.get_error() != OK or not game.replay.original or not game.replay.board:
			return false
	out.close()
	return true
