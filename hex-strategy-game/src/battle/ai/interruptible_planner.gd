extends RefCounted
## One planner per local seat. Only the main thread manages the active turn.

var _seat := GameplayAI.new()
var _turn := -1
var _match_id := ""
var _pending: Search


# Each worker owns its immutable input and mailbox. A detached worker cannot
# write to the next turn, even if a match reuses a turn number.
class Search:
	var view: Dictionary
	var ai: String
	var human: String
	var settings: Dictionary
	var started: int
	var deadline: int
	var definitions := {}
	var best: Dictionary
	var stopped := false
	var finished := false
	var lock := Mutex.new()

	# Keep the simulator's read-only loads in the resource cache, including
	# units that can be spawned during a selective continuation.
	func retain_definition(path: String) -> void:
		if definitions.has(path):
			return
		var definition := load(path) as UnitDefinition
		definitions[path] = definition
		for key in definition.ability_action_keys + definition.passive_action_keys:
			var config := Actions.get_action_config(key)
			if config.has("spawn_unit"):
				retain_definition(config.spawn_unit)

	func run() -> void:
		if settings.get("vanguard_depth", false):
			run_vanguard()
		else:
			run_progressive()
		lock.lock()
		finished = true
		lock.unlock()

	# The frozen profile has one full-width root. A submit during refinement
	# gets a complete snapshot, never the worker's mutable diagnostics.
	func run_vanguard() -> void:
		var root := GameplayAI.choose_actions(view, ai, human, settings, expired)
		if not root.valid or expired():
			return
		root.observation = view
		publish(root.duplicate(true), 1)
		var refined := GameplayAI.refine_vanguard(root, ai, human, started, expired)
		if refined.valid:
			publish(refined, 2)

	func run_progressive() -> void:
		var narrow := settings.duplicate(true)
		narrow.own_max_plans = mini(narrow.own_max_plans, 2)
		narrow.opponent_max_plans = mini(narrow.opponent_max_plans, 2)
		for stage in [1, 2]:
			if expired():
				return
			if stage == 1 and narrow == settings:
				continue
			var stage_settings := narrow if stage == 1 else settings
			var result := GameplayAI.choose_actions(view, ai, human, stage_settings, expired)
			if not result.valid:
				return
			publish(result, stage)

	func publish(result: Dictionary, stage: int) -> void:
		lock.lock()
		var now := Time.get_ticks_usec()
		if not stopped and now <= deadline:
			result.completed_stage = stage
			result.completed_usec = now - started
			result.fallback = ""
			best = result
		lock.unlock()

	func expired() -> bool:
		lock.lock()
		var done := stopped or Time.get_ticks_usec() >= deadline
		lock.unlock()
		return done

	func stop() -> Dictionary:
		lock.lock()
		stopped = true
		var decision := best
		lock.unlock()
		return decision


func start(
	world: Dictionary, match_id: String, turn: int, ai: String, human: String,
	settings: Dictionary, budget_ms: int
) -> void:
	if match_id == _match_id and turn <= _turn:
		return
	cancel()
	var search := Search.new()
	search.started = Time.get_ticks_usec()
	if settings.get("vanguard_depth", false):
		budget_ms = mini(budget_ms, ArenaPlaytestScenario.EXPERT_MS)
	search.deadline = search.started + budget_ms * 1000
	search.ai = ai
	search.human = human
	_match_id = match_id
	_turn = turn
	var view := _seat.observe(world, match_id, turn, ai, settings)
	var live := GameplayAI.resolve_settings(settings.duplicate(true))
	live.fixed_other_group_actions = {}
	search.view = view.duplicate(true)
	search.settings = live.duplicate(true)
	for group in view.groups:
		for unit in group.units:
			search.retain_definition(unit.def_path)
	search.best = {
		"valid": true, "actions": rest_orders(view, ai), "observation": view,
		"settings": live, "fallback": "rest", "diagnostics": {},
		"completed_stage": 0, "completed_usec": Time.get_ticks_usec() - search.started,
	}
	_pending = search
	if live.evaluator == GameplayAI.EVALUATOR_HANDWRITTEN and not search.expired():
		PlanningTasks.submit(search)
	else:
		search.finished = true


func is_finished() -> bool:
	if _pending == null:
		return true
	_pending.lock.lock()
	var done := _pending.finished or Time.get_ticks_usec() >= _pending.deadline
	_pending.lock.unlock()
	return done


# Progress only. Orders and scores stay private until commitment.
func completed_stage() -> int:
	if _pending == null:
		return 0
	_pending.lock.lock()
	var stage: int = _pending.best.completed_stage
	_pending.lock.unlock()
	return stage


func commit(match_id: String, turn: int) -> Dictionary:
	if _pending == null or match_id != _match_id or turn != _turn:
		return {}
	var search := _pending
	_pending = null
	var decision := search.stop()
	decision.observation = search.view.duplicate(true)
	decision.budget_ms = (search.deadline - search.started) / 1000
	decision.elapsed_usec = Time.get_ticks_usec() - search.started
	decision.early_submit = decision.elapsed_usec < decision.budget_ms * 1000
	return decision


func deliver_feedback(decision: Dictionary, simulation: Dictionary) -> Array[int]:
	return PureStateGameRollout.deliver_feedback(_seat, decision, simulation)


func cancel() -> void:
	if _pending != null:
		_pending.stop()
		_pending = null


static func rest_orders(view: Dictionary, ai: String) -> Array:
	var actions := []
	for group in view.groups:
		if group.name != ai:
			continue
		for unit in group.units:
			for option in PureStateLegalActions.get_legal_actions(view, unit.unit_id):
				if option.action_key in UnitDefinition.REST_ACTION_KEYS:
					actions.append(option)
					break
	return actions
