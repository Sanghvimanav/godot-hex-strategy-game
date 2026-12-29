extends Node
## One development opening per invocation. No evaluation pool, claim or training export.

const AI = preload("res://src/battle/ai/gameplay_ai.gd")
const Planner = preload("res://src/battle/ai/interruptible_planner.gd")
const EXPERT_MS := ArenaPlaytestScenario.EXPERT_MS
const Rules = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const SIDES := ["terran", "zerg"]
const IDENTITY := {
	"benchmark": "development_full_game",
	"arena_suite_version": "dev-v1",
	"map_profile": "economy_elimination_v1",
}


func _ready() -> void:
	get_tree().quit(_main())


func _main() -> int:
	var args := OS.get_cmdline_user_args()
	if args.size() != 2 or not args[0].begins_with("--request=") or not args[1].begins_with("--output="):
		return 1
	var target := args[1].trim_prefix("--output=")
	var request = JSON.parse_string(FileAccess.get_file_as_string(args[0].trim_prefix("--request=")))
	if not request is Dictionary or FileAccess.file_exists(target):
		return 1
	var result := run(request)
	if result.is_empty():
		printerr("Invalid development request, planning failure or replay mismatch")
		return 1
	var output := FileAccess.open(target, FileAccess.WRITE)
	if output == null:
		return 1
	output.store_string(JSON.stringify(result))
	output.close()
	return 0


static func _bounded(value: Variant, upper: int) -> bool:
	return (value is int or value is float) and value >= 1 and value <= upper and value == int(value)


static func run(request: Dictionary) -> Dictionary:
	var mode = request.get("mode")
	if mode == "identity" and request.size() == 1:
		return IDENTITY
	if not _bounded(request.get("seed"), 64):
		return {}
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var seed_id := int(request.seed)
	var result := {
		"seed": seed_id,
		"family": "extraction" if seed_id % 2 else "production",
		"initial_state": opening(seed_id),
	}
	if result.initial_state.is_empty():
		return {}
	if mode == "inspect" and request.size() == 2:
		return result
	if mode not in ["pair", "audit"] or not _bounded(request.get("max_turns"), 100):
		return {}
	if request.get("champion") != "balanced" or request.get("challenger") not in ["balanced", "selective", "retain", ArenaPlaytestScenario.SENTINEL]:
		return {}
	var audit: bool = mode == "audit"
	if request.size() != (6 if audit else 5):
		return {}
	var record = request.get("record")
	if audit and (not record is Dictionary or not record.get("games") is Array or record.games.size() != 2):
		return {}
	result.merge({"champion": request.champion, "challenger": request.challenger,
		"max_turns": int(request.max_turns), "games": []})
	for index in 2:
		var trace: Variant = record.games[index] if audit else {}
		if not trace is Dictionary or (audit and not trace.get("history") is Array):
			return {}
		var game := play_game(result, index, trace)
		if game.is_empty():
			return {}
		result.games.append(game)
	if audit:
		return {"verified": true} if _wire(result) == _wire(record) else {}
	return result


## A finite Cartesian product, not random sampling with replacement. IDs and
## rendering metadata cannot make two otherwise equal deployments distinct.
static func opening(seed_id: int) -> Dictionary:
	if seed_id < 1 or seed_id > 64:
		return {}
	var source := Scenarios.get_scenario_by_id("zerg_vs_terran_v2")
	if source.get("id") != "zerg_vs_terran_v2":
		return {}
	var state := {"hex_radius": 6, "groups": [], "tile_resources": source.tile_resources.duplicate(true)}
	for tile in state.tile_resources.values():
		tile.erase("resource_color")
	var index := seed_id - 1
	var cells := {
		"marine": [[1, 0], [2, 0], [1, 1], [2, -1]][(index >> 1) & 3],
		"zergling": [[-1, 0], [-2, 0], [-1, -1], [-2, 1]][(index >> 3) & 3],
		"scout": [[2, 2], [3, -1]][index >> 5],
		"excavator": [3, 0],
	}
	var next_id := 1
	for group in source.groups:
		var side := {"name": group.name, "resources": group.resources.duplicate(), "units": []}
		if seed_id % 2 == 0:
			side.resources.people = 3
		for spec in group.units:
			var stats := TurnExecutionCore.get_unit_def(spec.def_path)
			if stats.is_empty():
				return {}
			var kind: String = spec.def_path.get_file().get_basename()
			side.units.append({
				"unit_id": next_id, "def_path": spec.def_path,
				"cell": cells.get(kind, [spec.cell.x, spec.cell.y]),
				"health": stats.max_health, "max_health": stats.max_health,
				"energy": stats.start_energy, "max_energy": stats.max_energy,
				"is_active": true, "effects": [],
			})
			next_id += 1
		state.groups.append(side)
	return state


## Resolve one development fixture, including scripted synthetic test positions.
## External requests always go through run() for validation and full record comparison.
static func play_game(pair: Dictionary, challenger: int, replay: Dictionary) -> Dictionary:
	var seats := [AI.new(), AI.new()]
	var state: Dictionary = pair.initial_state
	var game := {
		"champion_group": SIDES[1 - challenger], "challenger_group": SIDES[challenger],
		"status": "turn_limit", "winner": "", "termination_reason": "turn_limit",
		"turns_played": pair.max_turns, "history": [],
	}
	var sentinel: bool = pair.get("challenger") == ArenaPlaytestScenario.SENTINEL
	var planner := Planner.new()
	if sentinel:
		game.challenger_settings = ArenaPlaytestScenario.search_settings(pair.challenger, "handwritten")
		if game.challenger_settings.is_empty():
			return {}
		game.policy_identity = ArenaPlaytestScenario.policy_identity(pair.challenger)
		game.delivery = "offline_expert"
		game.challenger_budget_ms = EXPERT_MS
	for turn in range(1, pair.max_turns + 1):
		var entry := {"turn": turn, "state_before": state, "decision_times_ms": {},
			"observation_sha256": {}, "command_hex_capture_completed": {"terran": false, "zerg": false}}
		var orders := {}
		var sentinel_decision := {}
		for index in 2:
			var side: String = SIDES[index]
			var view: Dictionary
			var timed: bool = sentinel and index == challenger
			if replay.is_empty() and timed:
				planner.start(state, "dev", turn, side, SIDES[1 - index], game.challenger_settings, EXPERT_MS)
				while not planner.is_finished():
					OS.delay_msec(1)
				sentinel_decision = planner.commit("dev", turn)
				if not sentinel_decision.get("valid", false) or sentinel_decision.settings != game.challenger_settings \
						or sentinel_decision.budget_ms != EXPERT_MS:
					return {}
				view = sentinel_decision.observation
				orders[side] = sentinel_decision.actions
				entry.decision_times_ms[side] = sentinel_decision.elapsed_usec / 1000.0
				var diagnostics: Dictionary = sentinel_decision.diagnostics
				var total: int = diagnostics.get("simulations_run", 0)
				if sentinel_decision.completed_stage == 2 and not diagnostics.has("depth"):
					return {}
				entry.sentinel = {
					"completed_stage": sentinel_decision.completed_stage,
					"completed_usec": sentinel_decision.completed_usec,
					"root_simulations": diagnostics.get("base_simulations", total),
					"simulations": total,
				}
			elif replay.is_empty():
				var profile: String = pair.challenger if index == challenger else pair.champion
				var settings := AI.handwritten_settings(8, 4, 8, 4)
				if profile == "selective":
					settings.selective_depth = true
				if profile == "retain":
					settings.retain_joint = true
				var start := Time.get_ticks_usec()
				var decision: Dictionary = seats[index].plan_turn(state, "dev", turn, side, SIDES[1 - index], settings)
				entry.decision_times_ms[side] = (Time.get_ticks_usec() - start) / 1000.0
				if not decision.valid:
					return {}
				if profile == "selective" and decision.diagnostics.get("selective_depth", {}).is_empty():
					return {}
				if profile == "retain" and decision.diagnostics.get("retain_joint", {}).is_empty():
					return {}
				view = decision.observation
				orders[side] = decision.actions
			else:
				if replay.history.size() < turn or not replay.history[turn - 1] is Dictionary:
					return {}
				var row: Dictionary = replay.history[turn - 1]
				if not row.get("decision_times_ms") is Dictionary:
					return {}
				var timing = row.decision_times_ms.get(side)
				if not (timing is int or timing is float) or not is_finite(timing) or timing <= 0:
					return {}
				entry.decision_times_ms[side] = timing
				var settings: Dictionary = game.challenger_settings if timed else {}
				view = seats[index].observe(state, "dev", turn, side, settings)
				if timed:
					sentinel_decision = {"observation": view, "settings": settings}
					if not row.get("sentinel") is Dictionary or row.sentinel.size() != 5 or not row.sentinel.has("confirmed_losses"):
						return {}
					entry.sentinel = row.sentinel.duplicate(true)
				orders[side] = _legal_orders(view, side, row.get(side + "_actions"))
				if orders[side] == null:
					return {}
			if timed and not _valid_work(entry.sentinel, entry.decision_times_ms[side], view, side, orders[side]):
				return {}
			entry.observation_sha256[side] = PureStateHash.hash_state(view)
			entry[side + "_actions"] = orders[side]
		var simulation := PureStateSimulator.simulate_turn(state, orders)
		if sentinel:
			if replay.is_empty():
				entry.sentinel.confirmed_losses = planner.deliver_feedback(sentinel_decision, simulation)
			else:
				entry.sentinel.confirmed_losses = PureStateGameRollout.deliver_feedback(seats[challenger], sentinel_decision, simulation)
		state = simulation.next_state
		if not simulation.capture.is_empty() or state.has("command_hexes"):
			return {}
		entry.state_after = state
		entry.alive_after = Rules.alive_counts(state, "terran", "zerg")
		game.history.append(entry)
		var outcome := Rules.elimination_outcome(state, "terran", "zerg")
		if not outcome.is_empty():
			game.status = "terminal"
			game.winner = outcome.winner
			game.termination_reason = outcome.termination_reason
			game.turns_played = turn
			break
	return game


## Work counts cover the published plan. Replay checks bounds, not clock authenticity.
static func _valid_work(work: Dictionary, ms: float, view: Dictionary, side: String, orders: Array) -> bool:
	if not _bounded(work.get("completed_usec"), EXPERT_MS * 1000) or work.completed_usec > round(ms * 1000):
		return false
	if work.get("completed_stage") == 0:
		return work.get("root_simulations") == 0 and work.get("simulations") == 0 and orders == Planner.rest_orders(view, side)
	if not _bounded(work.get("completed_stage"), 2) or not _bounded(work.get("root_simulations"), ArenaPlaytestScenario.ROOT_SIMULATIONS):
		return false
	if not _bounded(work.get("simulations"), 2147483647) or work.simulations < work.root_simulations:
		return false
	return work.completed_stage == 2 or work.simulations == work.root_simulations


## Recover typed orders from legal candidates. JSON numbers arrive as floats.
static func _legal_orders(view: Dictionary, side: String, submitted: Variant) -> Variant:
	if not submitted is Array:
		return null
	var eligible := {}
	for group in view.groups:
		if group.name != side:
			continue
		for unit in group.units:
			var legal := PureStateLegalActions.get_legal_actions(view, unit.unit_id)
			if not legal.is_empty():
				eligible[str(unit.unit_id)] = legal
	var orders := []
	for action in submitted:
		if not action is Dictionary:
			return null
		if not _bounded(action.get("unit_id"), 2147483647):
			return null
		var key := str(int(action.unit_id))
		for candidate in eligible.get(key, []):
			if _wire(candidate) == _wire(action):
				orders.append(candidate)
				eligible.erase(key)
				break
	return orders if eligible.is_empty() and orders.size() == submitted.size() else null


static func _wire(value: Dictionary) -> Dictionary:
	return JSON.parse_string(JSON.stringify(value))
