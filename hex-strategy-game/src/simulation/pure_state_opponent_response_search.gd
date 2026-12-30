extends RefCounted
class_name PureStateOpponentResponseSearch
## Robust one-turn simultaneous search over bounded own-plan and opponent-plan sets.
##
## Opponent plans are generated first. Their modeled movement destinations are then
## fed back into own proposal generation so legal attacks covering those future
## cells survive even when the cells are empty in the current planning state.
##
## Candidate sourcing also preserves four tactical intent buckets before final
## selection: commit / hold / reposition / disengage.
##
## Rank own plans by:
##   1. highest worst-case evaluation
##   2. highest average evaluation
##   3. highest own proposal score
##   4. deterministic plan signature

const PureStatePlans = preload("res://src/simulation/pure_state_plans.gd")
const PureStatePlanIntents = preload("res://src/simulation/pure_state_plan_intents.gd")
const PureStateCounterConditioning = preload("res://src/simulation/pure_state_counter_conditioning.gd")
const PureStateSimulator = preload("res://src/simulation/pure_state_simulator.gd")
const PureStateEvaluator = preload("res://src/simulation/pure_state_evaluator.gd")
const PureStateNeuralEvaluator = preload("res://src/simulation/pure_state_neural_evaluator.gd")

const EVALUATOR_HANDWRITTEN := "handwritten"
const EVALUATOR_NEURAL := "neural"
const HiddenFire = preload("res://src/simulation/hidden_fire.gd")
const HiddenHome = preload("res://src/simulation/hidden_home.gd")
const StageSupport = preload("res://src/simulation/stage_support.gd")
const DefensiveThreat = preload("res://src/simulation/defensive_threat.gd")
const CoordinatedPlans = preload("res://src/simulation/coordinated_plans.gd")
const TacticalTrade = preload("res://src/simulation/tactical_trade.gd")
const ForecastFire = preload("res://src/simulation/forecast_fire.gd")
const SecureEntry = preload("res://src/simulation/secure_entry.gd")
const VaryPaths = preload("res://src/simulation/vary_paths.gd")
const TerranGuard = preload("res://src/simulation/terran_guard.gd")
const TerranPosition = preload("res://src/simulation/terran_position.gd")
const TRIALS := {
	"lead_shot": preload("res://src/simulation/lead_shot.gd"),
	"spread_out": preload("res://src/simulation/spread_out.gd"),
	"measured_guard": preload("res://src/simulation/measured_guard.gd"),
	"fog_guard": preload("res://src/simulation/fog_guard.gd"),
	"fast_intercept": preload("res://src/simulation/fast_intercept.gd"),
	"cover_fire": preload("res://src/simulation/cover_fire.gd"),
	"safe_exit": preload("res://src/simulation/safe_exit.gd"),
	# Reconsider isolated entries after other proposals can introduce a new rush.
	"supported_hold": preload("res://src/simulation/supported_hold.gd"),
}
const RETAIN_LIMIT := 16
# At most one step of urgent guard credit per nonterminal leaf.
const EARLY_RETURN_BONUS := 48.0

const DEFAULT_OWN_MAX_ACTIONS_PER_UNIT := 8
const DEFAULT_OWN_MAX_PLANS := 12
const DEFAULT_OPPONENT_MAX_ACTIONS_PER_UNIT := 10
const DEFAULT_OPPONENT_MAX_PLANS := 8
const SOURCE_POOL_MULTIPLIER := 4


static func search(
	game_state: Dictionary,
	group_name: String,
	opponent_group_name: String,
	own_max_actions_per_unit: int = DEFAULT_OWN_MAX_ACTIONS_PER_UNIT,
	own_max_plans: int = DEFAULT_OWN_MAX_PLANS,
	opponent_max_actions_per_unit: int = DEFAULT_OPPONENT_MAX_ACTIONS_PER_UNIT,
	opponent_max_plans: int = DEFAULT_OPPONENT_MAX_PLANS,
	fixed_other_group_actions: Dictionary = {},
	evaluator_mode: String = EVALUATOR_HANDWRITTEN,
	evaluator_settings: Dictionary = {},
	tactical_settings: Dictionary = {},
	should_stop := Callable()
) -> Dictionary:
	var started_usec := Time.get_ticks_usec()
	var simulations_run := 0
	var widening: bool = tactical_settings.get("strength_widen", false) == true
	var invalid := _empty_result(group_name, opponent_group_name, evaluator_mode)
	if group_name.is_empty() or opponent_group_name.is_empty() or group_name == opponent_group_name:
		return invalid
	if evaluator_mode not in [EVALUATOR_HANDWRITTEN, EVALUATOR_NEURAL]:
		invalid["error"] = "unsupported_evaluator"
		return invalid
	if own_max_actions_per_unit <= 0 or own_max_plans <= 0:
		return invalid
	if opponent_max_actions_per_unit <= 0 or opponent_max_plans <= 0:
		return invalid
	if not _has_group(game_state, group_name) or not _has_group(game_state, opponent_group_name):
		return invalid

	var opponent_pool_limit := maxi(opponent_max_plans, opponent_max_plans * SOURCE_POOL_MULTIPLIER)
	var opponent_pool := PureStatePlans.get_candidate_plans(
		game_state,
		opponent_group_name,
		opponent_max_actions_per_unit,
		opponent_pool_limit,
		true
	)
	if should_stop.is_valid() and should_stop.call():
		if widening:
			invalid.strength_interrupted = true
		return invalid
	var opponent_candidates := PureStatePlanIntents.select_opponent_candidates(
		game_state,
		opponent_group_name,
		opponent_pool,
		opponent_max_plans
	)
	# Only re-rank the observer's ordinary root pool. Keep the same width and
	# freeze replies before our own candidate generation or proposal inference.
	const Position = preload("res://src/battle/ai/position_value.gd")
	var reply_trace := {}
	var ranker = tactical_settings.get("reply_ranker")
	if tactical_settings.has("reply_checkpoint"):
		invalid.error = "invalid_reply_checkpoint"
		var source = tactical_settings.reply_checkpoint
		if not source is Dictionary or ranker != null or game_state.get("observer_group") != group_name \
				or not fixed_other_group_actions.is_empty() or evaluator_mode != EVALUATOR_HANDWRITTEN \
				or not game_state.get("command_hexes", {}).has_all([group_name, opponent_group_name]):
			return invalid
		const Policy = preload("res://src/battle/ai/proposal_model.gd")
		var policy_source = tactical_settings.get("proposal_checkpoint")
		var shared: bool = policy_source is Dictionary and source.get("sha256") == policy_source.get("sha256")
		var model := Policy.load_checkpoint(source) if shared else Position.load_reply(source)
		if shared and (model.get("format") != Policy.Spatial.FORMAT or not model.get("attention")):
			return invalid
		if model.is_empty():
			return invalid
		reply_trace = {"sha256": source.sha256, "evaluations": 0, "sample": {},
			"width": opponent_candidates.size(), "selected": [], "pool_size": opponent_pool.size()}
		if shared:
			ranker = Policy.rank_replies.bind(model, reply_trace)
		else:
			ranker = Position.Reply.rank.bind(model, reply_trace)
	if ranker != null and not opponent_candidates.is_empty():
		invalid.error = "invalid_reply_selection"
		var width := opponent_candidates.size()
		var indices: Array = ranker.call(game_state, opponent_pool, width)
		if indices.size() != width:
			return invalid
		var selected := []
		for i in indices:
			if not i is int or i < 0 or i >= opponent_pool.size() or opponent_pool[i] in selected:
				return invalid
			selected.append(opponent_pool[i])
		opponent_candidates = PureStatePlanIntents.select_opponent_candidates(
			game_state, opponent_group_name, selected, opponent_max_plans)
		if opponent_candidates.size() != width:
			return invalid
		if not reply_trace.is_empty():
			reply_trace.selected = indices
	if opponent_candidates.is_empty():
		opponent_candidates = [{"actions": [], "proposal_score": 0.0, "intent": PureStatePlanIntents.HOLD}]
	var counter_condition_cells := PureStateCounterConditioning.get_condition_cells(opponent_candidates)

	var own_pool_limit := maxi(own_max_plans, own_max_plans * SOURCE_POOL_MULTIPLIER)
	var choices := {}
	var joint_enabled: bool = tactical_settings.get("joint_edits", false) == true
	var retain: bool = tactical_settings.get("retain_joint", false) == true
	var guard: bool = tactical_settings.get("terran_guard", false) == true
	var position: bool = tactical_settings.get("terran_position", false) == true
	var forecast: bool = tactical_settings.get("forecast_fire", false) == true
	var secure: bool = tactical_settings.get("secure_entry", false) == true
	var vary: bool = tactical_settings.get("vary_paths", false) == true
	var trials := []
	for key in TRIALS:
		if tactical_settings.get(key, false) == true:
			trials.append(key)
	if "supported_hold" in trials and not secure:
		invalid.error = "supported_hold_requires_secure_entry"
		return invalid
	if "measured_guard" in trials and "fog_guard" in trials:
		invalid.error = "conflicting_command_guards"
		return invalid
	var retain_attack: bool = tactical_settings.get("retain_attack", false) == true
	var duel_fix: bool = tactical_settings.get("duel_fix", false) == true
	if duel_fix and not retain_attack:
		invalid.error = "duel_fix_requires_retain_attack"
		return invalid
	var early_return: bool = tactical_settings.get("early_return", false) == true
	if early_return and ("measured_guard" not in trials or retain_attack):
		invalid.error = "early_return_requires_measured_guard_without_retention"
		return invalid
	var cache_formation: bool = tactical_settings.get("cache_formation", false) == true
	if cache_formation and "spread_out" not in trials:
		invalid.error = "formation_cache_requires_spread_out"
		return invalid
	var formation_reuses := 0
	var cache_cover: bool = tactical_settings.get("cache_cover_fire", false) == true
	if cache_cover and "cover_fire" not in trials:
		invalid.error = "cover_cache_requires_cover_fire"
		return invalid
	var cover_reuses := 0
	var preserve_race: bool = tactical_settings.get("preserve_race", false) == true
	if preserve_race and ("measured_guard" not in trials or early_return or retain_attack):
		invalid.error = "race_requires_measured_guard_without_other_defense_trials"
		return invalid
	var retain_hold: bool = tactical_settings.get("retain_hold", false) == true
	var survive_hold: bool = tactical_settings.get("survive_hold", false) == true
	if survive_hold and not retain_hold:
		invalid.error = "survive_hold_requires_retain_hold"
		return invalid
	if retain_hold and ("supported_hold" not in trials or retain_attack or early_return or preserve_race):
		invalid.error = "hold_requires_supported_hold_without_other_trials"
		return invalid
	var race_shot: bool = tactical_settings.get("race_shot", false) == true
	if race_shot and (not cache_cover or not cache_formation or not forecast or not secure or not vary
			or "measured_guard" not in trials or "lead_shot" not in trials
			or "fast_intercept" not in trials or "supported_hold" not in trials or "safe_exit" not in trials
			or widening or retain_attack or early_return or retain_hold):
		invalid.error = "race_shot_requires_cached_vanguard"
		return invalid
	var threat: bool = tactical_settings.get("defensive_threat", false)
	var support: bool = tactical_settings.get("coordinated_plans", false)
	var trade: bool = tactical_settings.get("tactical_trade", false)
	var staging: bool = tactical_settings.get("stage_support", false)
	var fire_enabled: bool = tactical_settings.get("hidden_fire", false)
	var home_enabled: bool = tactical_settings.get("hidden_home", false)
	if (fire_enabled or home_enabled) and (not staging or not game_state.has("tracks") \
			or game_state.get("observer_group") != group_name):
		invalid.error = "hidden_risk_requires_observed_coordinated"
		return invalid
	if staging and not (threat and support and trade):
		invalid.error = "staging_requires_combined_arms"
		return invalid
	if (threat or support or trade) and (not race_shot or not preserve_race or not fixed_other_group_actions.is_empty()):
		invalid.error = "combined_arms_requires_unpinned_vanguard_combined"
		return invalid
	var experimental := retain_attack or forecast or secure or vary or not trials.is_empty()
	if widening and (not should_stop.is_valid() or own_max_plans <= 4 or not cache_cover or not cache_formation
			or not forecast or not secure or not vary or "measured_guard" not in trials
			or retain_attack or early_return or preserve_race or retain_hold):
		invalid.error = "unsupported_strength_trial"
		return invalid
	if experimental and ((own_max_plans != 4 and not widening) or opponent_max_plans != 4 or retain or joint_enabled
			or evaluator_mode != EVALUATOR_HANDWRITTEN or tactical_settings.get("selective_depth", false)
			or tactical_settings.get("distinct_threats", false)
			or tactical_settings.get("exploration_profile", "greedy") != "greedy"):
		invalid.error = "unsupported_tactical_trial"
		return invalid
	if (guard or position) and not retain:
		invalid.error = "terran_proposals_require_retain_joint"
		return invalid
	if retain and (own_max_plans != 4 or opponent_max_plans != 4 or joint_enabled
			or evaluator_mode != EVALUATOR_HANDWRITTEN or tactical_settings.get("selective_depth", false)
			or tactical_settings.get("distinct_threats", false)
			or tactical_settings.get("exploration_profile", "greedy") != "greedy"):
		invalid.error = "unsupported_retain_joint_settings"
		return invalid
	var own_base_pool := PureStatePlans.get_candidate_plans(
		game_state,
		group_name,
		own_max_actions_per_unit,
		own_pool_limit,
		true,
		choices if joint_enabled or retain or vary else null
	)
	if should_stop.is_valid() and should_stop.call():
		if widening:
			invalid.strength_interrupted = true
			invalid.simulations_run = simulations_run
		return invalid
	var own_pool := PureStateCounterConditioning.inject_counter_plans(
		game_state,
		group_name,
		own_base_pool,
		counter_condition_cells
	)
	var counter_injected_source_candidates := maxi(0, own_pool.size() - own_base_pool.size())
	var own_candidates := PureStatePlanIntents.select_own_candidates(
		game_state,
		group_name,
		own_pool,
		own_max_plans
	)
	if own_candidates.is_empty():
		return invalid

	var tracing: bool = tactical_settings.get("trace_replacements", false)
	var trace := {}
	var joint_edit := {}
	if joint_enabled:
		if tracing:
			trace.joint_edits = {"eligible": false, "replaced": false, "slot": -1, "reason": "no_slot"}
		joint_edit = PureStatePlans.try_joint_edit(
			game_state, group_name, own_candidates, choices, trace.get("joint_edits", {})
		)

	# Keep the original conditioning cells and own rows fixed for this comparison.
	var distinct_threat_replaced := false
	if tracing and tactical_settings.get("distinct_threats", false):
		trace.distinct_threats = {"eligible": false, "replaced": false, "slot": -1, "reason": "reply_width"}
	if tactical_settings.get("distinct_threats", false) and opponent_max_plans == 4:
		var revised := preload("res://src/simulation/distinct_threats.gd").select(
			game_state, opponent_candidates, opponent_pool, own_candidates, trace.get("distinct_threats", {})
		)
		distinct_threat_replaced = revised != opponent_candidates
		opponent_candidates = revised

	var effects := {"reply_changed": false, "adjusted_leaves": 0, "alternative": "off"}
	if forecast:
		var predicted := ForecastFire.select(game_state, group_name, own_candidates, opponent_candidates, opponent_pool)
		effects.reply_changed = predicted != opponent_candidates
		opponent_candidates = predicted

	# Use only the seat observation and the same modeled replies for every row.
	if retain_attack or not trials.is_empty():
		if game_state.get("observer_group") != group_name:
			invalid.error = "trial_requires_observation"
			return invalid
		effects.trials = trials
		for key in trials:
			var proposed: Array = TRIALS[key].revise(game_state, group_name, own_candidates, opponent_candidates)
			if proposed.size() != own_candidates.size():
				invalid.error = "tactical_trial_changed_width"
				return invalid
			own_candidates = proposed

	# Give all root plans the same counterplay, including the new joint alternative.
	if support:
		var coordinated := CoordinatedPlans.revise(game_state, group_name, own_candidates, opponent_candidates)
		if coordinated.size() != own_candidates.size():
			invalid.error = "changed_own_width"
			return invalid
		effects.coordinated_plans = coordinated != own_candidates
		own_candidates = coordinated
	# Keep hidden possibilities outside legal actions, replies and simulation.
	var tracks: Dictionary = game_state.get("tracks", {})
	var fire := HiddenFire.prepare(game_state, group_name, tracks) if fire_enabled else {}
	var home := HiddenHome.prepare(game_state, group_name, tracks) if home_enabled else {}
	if staging:
		var proposal := StageSupport.propose(game_state, group_name, opponent_group_name, own_candidates, fire)
		effects.stage_support = proposal
		if not proposal.is_empty():
			own_candidates[proposal.slot] = proposal
	if not home.is_empty():
		var defense := HiddenHome.propose(game_state, group_name, own_candidates, home)
		if not defense.is_empty() and own_candidates.size() >= 3:
			var slot := own_candidates.size() - 1
			if effects.stage_support.get("slot", -1) == slot:
				slot -= 1
			own_candidates[slot] = defense
		effects.hidden_home = home
	if threat:
		var revised_replies := DefensiveThreat.revise(game_state, group_name, own_candidates, opponent_candidates)
		if revised_replies.size() != opponent_candidates.size():
			invalid.error = "changed_reply_width"
			return invalid
		effects.defensive_threat = revised_replies != opponent_candidates
		opponent_candidates = revised_replies
	if trade:
		effects.tactical_trade = 0

	var attack := {}
	var changed_companion := false
	if retain_attack:
		attack = _direct_attack(game_state, group_name, own_candidates)
		if not attack.is_empty():
			if duel_fix:
				changed_companion = _protect_companion(game_state, group_name, attack, own_candidates, opponent_candidates)
			own_candidates[1] = attack

	var hold := _hold_candidate(game_state, group_name, opponent_group_name, own_candidates, survive_hold) if retain_hold else {}
	if not hold.is_empty():
		own_candidates[1] = hold
	# The model sees every legal order independently of the bounded beam.
	# Replace only an own row, after the modeled replies have been frozen.
	var insertion := {}
	if tactical_settings.get("audit_proposal_replies", false):
		insertion.before = own_candidates.map(func(row): return row.actions)
	var learned := {}
	var value_model := {}
	var value_trace := {}
	if tactical_settings.has("value_checkpoint"):
		invalid.error = "invalid_value_checkpoint"
		var source = tactical_settings.value_checkpoint
		if not source is Dictionary or game_state.get("observer_group") != group_name \
				or evaluator_mode != EVALUATOR_HANDWRITTEN or tactical_settings.get("selective_depth", false) \
				or not fixed_other_group_actions.is_empty():
			return invalid
		value_model = Position.load_checkpoint(source)
		if value_model.is_empty():
			return invalid
		value_trace = {"sha256": source.sha256, "evaluations": 0, "sample": {}}
	var timing := {}
	if tactical_settings.has("proposal_checkpoint"):
		const Model = preload("res://src/battle/ai/proposal_model.gd")
		const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")
		var descriptor = tactical_settings.proposal_checkpoint
		invalid.error = "invalid_proposal_checkpoint"
		if not descriptor is Dictionary or game_state.get("observer_group") != group_name \
				or game_state.groups.size() != 2 or evaluator_mode != EVALUATOR_HANDWRITTEN \
				or not game_state.get("command_hexes", {}).has_all([group_name, opponent_group_name]):
			return invalid
		var load_start := Time.get_ticks_usec()
		var model := Model.load_checkpoint(descriptor)
		if model.is_empty():
			return invalid
		var loaded := Time.get_ticks_usec()
		var inputs := Inputs.from_view(game_state)
		if model.format in [Model.Spatial.FORMAT, Model.Tactical.FORMAT]:
			timing = {"load": loaded - load_start, "encoding": Time.get_ticks_usec() - loaded}
		learned = Model.propose(game_state, inputs, model, null, timing)
		learned.sha256 = descriptor.sha256
		# Complete teams contain one action per unit. Submission order is incidental.
		learned.replaced = not own_candidates.any(func(row):
			return row.actions.size() == learned.actions.size() and learned.actions.all(row.actions.has))
		var slot := own_candidates.size() - 1
		if learned.replaced and tactical_settings.get("protect_command_shots", false):
			slot = _insertion_slot(game_state, group_name, opponent_group_name, own_candidates)
			learned.replaced = slot >= 0
		if learned.replaced:
			own_candidates[slot] = {"actions": learned.actions, "proposal_score": learned.score,
				"intent": PureStatePlanIntents.classify_plan(game_state, group_name, learned.actions)}
		invalid.error = ""
	if not insertion.is_empty():
		# Sentinel may append path alternatives later using spare simulations.
		insertion.after = own_candidates.map(func(row): return row.actions)
	var race := TRIALS.measured_guard.Guard.race_runner(game_state, group_name, own_candidates, opponent_candidates) if preserve_race else {}
	var shot_race := TRIALS.lead_shot.shot_race(game_state, group_name, own_candidates, opponent_candidates) if race_shot else {}
	var return_home := _early_home(game_state, group_name, opponent_candidates) if early_return else {}
	var return_active := false
	var own_intent_counts := PureStatePlanIntents.count_intents(own_candidates)
	var opponent_intent_counts := PureStatePlanIntents.count_intents(opponent_candidates)
	var ranked: Array = []
	var best_full: Dictionary = {}
	var selective := bool(tactical_settings.get("selective_depth", false)) and evaluator_mode == EVALUATOR_HANDWRITTEN
	# Reserve a complete matrix before extending any cell. Never favor earlier
	# rows if there isn't room for one continuation per response.
	var depth := {
		"fits": own_candidates.size() * opponent_candidates.size() * 2 <= 32,
		"capture": 0, "lethal": 0, "continued": 0, "budget_skips": 0,
	}
	var pruned_candidates := 0
	var use_neural_batch := (
		evaluator_mode == EVALUATOR_NEURAL
		and bool(evaluator_settings.get("batch_evaluation", true))
	)
	var neural_batch_calls := 0
	var neural_batch_leaf_requests := 0
	var neural_unique_runtime_states := 0
	var neural_cache_hits := 0
	var neural_runtime_ms := 0.0

	# Evaluate the retained search first, then allow defense first use of spare work.
	var extra := {}
	var trial := {"guard": "off", "position": "off"}
	var proposals := []
	if retain:
		proposals.append("joint")
	if vary:
		proposals.append("alternative")
	if group_name == "terran":
		if guard:
			proposals.append("guard")
		if position:
			proposals.append("position")
	var original_count := own_candidates.size()
	for index in range(original_count + proposals.size()):
		var own_variant
		if index < original_count:
			own_variant = own_candidates[index]
		else:
			if should_stop.is_valid() and should_stop.call():
				if widening:
					invalid.strength_interrupted = true
					invalid.simulations_run = simulations_run
				return invalid
			var kind: String = proposals[index - original_count]
			var fits := widening or simulations_run + opponent_candidates.size() <= RETAIN_LIMIT
			if kind == "joint":
				extra = _extra_joint(game_state, group_name, own_candidates, choices)
				extra.baseline_simulations = simulations_run
				if not extra.has("plan"):
					continue
				if not fits:
					extra.reason = "budget"
					continue
				own_variant = extra.plan
			elif kind == "alternative":
				if not fits:
					effects.alternative = "budget"
					continue
				own_variant = VaryPaths.propose(game_state, group_name, best_full, choices, opponent_candidates, ranked)
				if own_variant.is_empty() or ranked.any(func(row): return row.actions == own_variant.actions):
					effects.alternative = "none"
					continue
				effects.alternative = "added"
			else:
				if not fits:
					trial[kind] = "budget"
					continue
				var generator = TerranGuard if kind == "guard" else TerranPosition
				own_variant = generator.propose(game_state, best_full, choices, opponent_candidates, ranked)
				if own_variant.is_empty():
					trial[kind] = "none"
					continue
				if ranked.any(func(row): return row.actions == own_variant.actions):
					trial[kind] = "duplicate"
					continue
				trial[kind] = "added"
			own_candidates.append(own_variant)
			own_intent_counts = PureStatePlanIntents.count_intents(own_candidates)
		if not (own_variant is Dictionary):
			continue
		var own: Dictionary = own_variant
		var own_actions: Array = own.get("actions", []).duplicate(true)
		var hidden_score := HiddenFire.adjustment(game_state, group_name, own_actions, fire) \
				+ HiddenHome.adjustment(game_state, group_name, own_actions, home)
		# The observation, own actions and full reply list stay fixed only within this row.
		var cover: Variant = {} if cache_cover else null
		var formation: Variant = {} if cache_formation else null
		var response_count := 0
		var sum_evaluation := 0.0
		var worst_result: Dictionary = {}
		var pruned := false

		if use_neural_batch:
			var leaf_entries: Array = []
			var leaf_states: Array = []
			for opponent_variant in opponent_candidates:
				if not (opponent_variant is Dictionary):
					continue
				var opponent: Dictionary = opponent_variant
				var opponent_actions: Array = opponent.get("actions", []).duplicate(true)
				var submitted := _build_player_actions(
					game_state,
					group_name,
					own_actions,
					opponent_group_name,
					opponent_actions,
					fixed_other_group_actions
				)
				var simulation := PureStateSimulator.simulate_turn(game_state, submitted)
				var next_state: Dictionary = simulation.get("next_state", {})
				leaf_entries.append({
					"opponent": opponent,
					"opponent_actions": opponent_actions,
					"next_state": next_state,
					"recording": simulation.get("recording", {}),
				})
				leaf_states.append(next_state)

			# Batched neural evaluation simulates every opponent leaf before minimax
			# pruning is examined. Count the actual simulations performed, not only
			# the responses later consumed by the ranking loop.
			simulations_run += leaf_states.size()
			var breakdowns := PureStateNeuralEvaluator.evaluate_many_breakdowns(
				leaf_states,
				group_name,
				opponent_group_name,
				evaluator_settings
			)
			neural_batch_calls += 1
			neural_batch_leaf_requests += leaf_states.size()
			if breakdowns.size() != leaf_entries.size():
				invalid["error"] = "evaluation_failed"
				invalid["evaluation_error"] = "neural_batch_size_mismatch"
				invalid["simulations_run"] = simulations_run
				invalid["elapsed_ms"] = float(Time.get_ticks_usec() - started_usec) / 1000.0
				return invalid
			if not breakdowns.is_empty() and breakdowns[0] is Dictionary:
				var batch_diag: Dictionary = (breakdowns[0] as Dictionary).get("neural_batch", {})
				neural_unique_runtime_states += int(batch_diag.get("unique_runtime_states", 0))
				neural_cache_hits += int(batch_diag.get("cache_hits", 0))
				var runtime_timing: Dictionary = batch_diag.get("runtime_timing_ms", {})
				neural_runtime_ms += float(runtime_timing.get("total_ms", 0.0))

			for leaf_index in range(leaf_entries.size()):
				var entry: Dictionary = leaf_entries[leaf_index]
				var breakdown: Dictionary = breakdowns[leaf_index]
				if not bool(breakdown.get("valid", false)):
					invalid["error"] = "evaluation_failed"
					invalid["evaluation_error"] = str(breakdown.get("error", ""))
					invalid["simulations_run"] = simulations_run
					invalid["elapsed_ms"] = float(Time.get_ticks_usec() - started_usec) / 1000.0
					return invalid
				var opponent: Dictionary = entry.get("opponent", {})
				var evaluation := float(breakdown.get("total", 0.0))
				var response := {
					"evaluation_score": evaluation,
					"opponent_actions": (entry.get("opponent_actions", []) as Array).duplicate(true),
					"opponent_proposal_score": float(opponent.get("proposal_score", 0.0)),
					"opponent_intent": str(opponent.get("intent", "")),
					"evaluation_breakdown": breakdown,
				}
				response_count += 1
				sum_evaluation += evaluation
				if worst_result.is_empty() or _response_is_worse(response, worst_result):
					worst_result = response.duplicate(true)
					worst_result["next_state"] = (entry.get("next_state", {}) as Dictionary).duplicate(true)
					worst_result["recording"] = entry.get("recording", {})
				if not best_full.is_empty():
					var current_worst := float(worst_result.get("evaluation_score", 0.0))
					var best_worst := float(best_full.get("worst_case_score", 0.0))
					if current_worst < best_worst and not is_equal_approx(current_worst, best_worst):
						pruned = true
						pruned_candidates += 1
						break
		else:
			for opponent_variant in opponent_candidates:
				if should_stop.is_valid() and should_stop.call():
					if widening:
						invalid.strength_interrupted = true
						invalid.simulations_run = simulations_run
					return invalid
				if not (opponent_variant is Dictionary):
					continue
				var opponent: Dictionary = opponent_variant
				var opponent_actions: Array = opponent.get("actions", []).duplicate(true)
				var submitted := _build_player_actions(
					game_state,
					group_name,
					own_actions,
					opponent_group_name,
					opponent_actions,
					fixed_other_group_actions
				)
				var simulation := PureStateSimulator.simulate_turn(game_state, submitted)
				var next_state: Dictionary = simulation.get("next_state", {})
				var breakdown := _evaluate_leaf(
					next_state,
					group_name,
					opponent_group_name,
					evaluator_mode,
					evaluator_settings
				)
				if not bool(breakdown.get("valid", false)):
					invalid["error"] = "evaluation_failed"
					invalid["evaluation_error"] = str(breakdown.get("error", ""))
					invalid["simulations_run"] = simulations_run + 1
					invalid["elapsed_ms"] = float(Time.get_ticks_usec() - started_usec) / 1000.0
					return invalid
				if secure:
					var adjusted := SecureEntry.adjust(next_state, group_name, breakdown)
					effects.adjusted_leaves += int(adjusted.total != breakdown.total)
					breakdown = adjusted
				if not trials.is_empty() and next_state.get("turn_outcome", {}).is_empty() and breakdown.get("termination_reason", "") == "":
					for key in trials:
						if key == "supported_hold":
							breakdown = TRIALS[key].adjust(game_state, group_name, next_state, breakdown)
						elif not shot_race.is_empty() and key == "lead_shot":
							breakdown = TRIALS[key].adjust(game_state, group_name, own_actions, opponent_candidates, breakdown, shot_race)
						elif not race.is_empty() and key == "measured_guard":
							breakdown = TRIALS[key].Guard.adjust(game_state, group_name, own_actions, opponent_candidates, breakdown, true, race)
						elif cache_cover and key == "cover_fire":
							breakdown = TRIALS[key].adjust(game_state, group_name, own_actions, opponent_candidates, breakdown, cover)
						elif cache_formation and key == "spread_out":
							breakdown = TRIALS[key].adjust(game_state, group_name, own_actions, opponent_candidates, breakdown, formation)
						else:
							breakdown = TRIALS[key].adjust(game_state, group_name, own_actions, opponent_candidates, breakdown)
					if hidden_score != 0 and breakdown.terminal == 0 and not breakdown.draw:
						breakdown.total += hidden_score
						breakdown.hidden_score = hidden_score
					if staging:
						breakdown.stage_support = StageSupport.adjustment(game_state, next_state, own_actions, effects.stage_support)
						breakdown.total += breakdown.stage_support
					if trade:
						breakdown = TacticalTrade.adjust(game_state, group_name, next_state, breakdown)
						effects.tactical_trade += int(breakdown.has("tactical_trade"))
					if not return_home.is_empty() and breakdown.terminal == 0 and not breakdown.draw \
							and _can_return(game_state, next_state, own_actions, return_home):
						breakdown.early_return = EARLY_RETURN_BONUS
						breakdown.total += breakdown.early_return
						return_active = true
				if not value_model.is_empty() and breakdown.terminal == 0 and not breakdown.draw and breakdown.termination_reason == "":
					var prediction := Position.predict(value_model, next_state)
					if not is_finite(prediction) or prediction < 0 or prediction > 1:
						invalid.error = "invalid_value_observation"
						return invalid
					# One objective weight at either extreme, neutral at a draw.
					breakdown.value_bonus = (2 * prediction - 1) * PureStateEvaluator.OBJECTIVE_WEIGHT
					breakdown.total += breakdown.value_bonus
					if value_trace.evaluations == 0:
						value_trace.sample = {"state": next_state, "prediction": prediction}
					value_trace.evaluations += 1
				if selective and breakdown.valid:
					var continuation := _continue_threat(next_state, group_name, opponent_group_name, depth)
					if not continuation.is_empty():
						simulations_run += 1
						breakdown = continuation
				var evaluation := float(breakdown.get("total", 0.0))
				var response := {
					"evaluation_score": evaluation,
					"opponent_actions": opponent_actions,
					"opponent_proposal_score": float(opponent.get("proposal_score", 0.0)),
					"opponent_intent": str(opponent.get("intent", "")),
					"evaluation_breakdown": breakdown,
				}
				response_count += 1
				simulations_run += 1
				sum_evaluation += evaluation
				if worst_result.is_empty() or _response_is_worse(response, worst_result):
					worst_result = response.duplicate(true)
					worst_result["next_state"] = next_state
					worst_result["recording"] = simulation.get("recording", {})
				if not best_full.is_empty():
					var current_worst := float(worst_result.get("evaluation_score", 0.0))
					var best_worst := float(best_full.get("worst_case_score", 0.0))
					if current_worst < best_worst and not is_equal_approx(current_worst, best_worst):
						pruned = true
						pruned_candidates += 1
						break

		if response_count <= 0 or worst_result.is_empty():
			continue

		var result := {
			"actions": own_actions,
			"intent": str(own.get("intent", "")),
			"proposal_score": float(own.get("proposal_score", 0.0)),
			"counter_conditioned": bool(own.get("counter_conditioned", false)),
			"counter_cells": (own.get("counter_cells", []) as Array).duplicate(true),
			"worst_case_score": float(worst_result.get("evaluation_score", 0.0)),
			"average_score": sum_evaluation / float(response_count),
			"average_complete": not pruned,
			"pruned": pruned,
			"responses_considered": response_count,
			"responses_total": opponent_candidates.size(),
			"worst_response_actions": (worst_result.get("opponent_actions", []) as Array).duplicate(true),
			"worst_response_intent": str(worst_result.get("opponent_intent", "")),
			"worst_response_proposal_score": float(worst_result.get("opponent_proposal_score", 0.0)),
			"worst_evaluation_breakdown": (worst_result.get("evaluation_breakdown", {}) as Dictionary).duplicate(true),
		}
		if hidden_score != 0:
			result.hidden_score = hidden_score
		ranked.append(result)

		if cache_cover:
			cover_reuses += cover.get("reuses", 0)
		if cache_formation:
			formation_reuses += formation.get("reuses", 0)
		if not pruned and (best_full.is_empty() or _own_result_before(result, best_full)):
			best_full = result.duplicate(true)
			best_full["worst_next_state"] = (worst_result.get("next_state", {}) as Dictionary).duplicate(true)
			best_full["worst_recording"] = (worst_result.get("recording", {}) as Dictionary).duplicate(true)

	if ranked.is_empty() or best_full.is_empty():
		return invalid

	ranked.sort_custom(_own_result_before)
	var elapsed_ms := float(Time.get_ticks_usec() - started_usec) / 1000.0
	var diagnostics := {
		"valid": true,
		"error": "",
		"evaluator": evaluator_mode,
		"group_name": group_name,
		"opponent_group_name": opponent_group_name,
		"joint_edit": joint_edit,
		"own_base_source_candidates": own_base_pool.size(),
		"own_source_candidates": own_pool.size(),
		"counter_injected_source_candidates": counter_injected_source_candidates,
		"counter_condition_cells": counter_condition_cells.duplicate(true),
		"opponent_source_candidates": opponent_pool.size(),
		"distinct_threat_replaced": distinct_threat_replaced,
		"own_candidates_considered": ranked.size(),
		"opponent_candidates_considered": opponent_candidates.size(),
		"own_candidate_intent_counts": own_intent_counts,
		"opponent_candidate_intent_counts": opponent_intent_counts,
		"simulations_run": simulations_run,
		"selective_depth": depth if selective else {},
		"pruned_candidates": pruned_candidates,
		"elapsed_ms": elapsed_ms,
		"neural_batch_evaluation": use_neural_batch,
		"neural_batch_calls": neural_batch_calls,
		"neural_batch_leaf_requests": neural_batch_leaf_requests,
		"neural_unique_runtime_states": neural_unique_runtime_states,
		"neural_cache_hits": neural_cache_hits,
		"neural_runtime_ms": neural_runtime_ms,
		"best_actions": (best_full.get("actions", []) as Array).duplicate(true),
		"best_intent": str(best_full.get("intent", "")),
		"best_counter_conditioned": bool(best_full.get("counter_conditioned", false)),
		"best_counter_cells": (best_full.get("counter_cells", []) as Array).duplicate(true),
		"best_proposal_score": float(best_full.get("proposal_score", 0.0)),
		"best_worst_case_score": float(best_full.get("worst_case_score", 0.0)),
		"best_average_score": float(best_full.get("average_score", 0.0)),
		"best_worst_response_actions": (best_full.get("worst_response_actions", []) as Array).duplicate(true),
		"best_worst_response_intent": str(best_full.get("worst_response_intent", "")),
		"best_worst_response_proposal_score": float(best_full.get("worst_response_proposal_score", 0.0)),
		"best_worst_evaluation_breakdown": (best_full.get("worst_evaluation_breakdown", {}) as Dictionary).duplicate(true),
		"best_worst_next_state": (best_full.get("worst_next_state", {}) as Dictionary).duplicate(true),
		"best_worst_recording": (best_full.get("worst_recording", {}) as Dictionary).duplicate(true),
		"ranked_results": ranked,
	}
	if tactical_settings.get("audit_proposal_replies", false):
		diagnostics.insertion = insertion
		diagnostics.audit_replies = opponent_candidates.map(func(row): return row.actions)
	if not learned.is_empty():
		diagnostics.learned_proposal = learned
		if timing:
			timing.search = roundi(elapsed_ms * 1000) - timing.load - timing.encoding - timing.inference
			diagnostics.proposal_timing_usec = timing
	if widening:
		diagnostics.strength_width = own_max_plans
	if retain_hold:
		diagnostics.retain_hold = {"replaced": not hold.is_empty()}
		if survive_hold:
			diagnostics.retain_hold.survive_hold = true
	if race_shot:
		diagnostics.race_shot = {"eligible": not shot_race.is_empty()}
	if preserve_race:
		diagnostics.preserve_race = {"eligible": not race.is_empty()}
	if cache_cover:
		diagnostics.cover_reuses = cover_reuses
	if cache_formation:
		diagnostics.formation_reuses = formation_reuses
	if early_return:
		diagnostics.early_return = {"active": return_active}
	if retain_attack:
		diagnostics.retain_attack = {"replacements": int(not attack.is_empty())}
	if duel_fix:
		diagnostics.duel_fix = {"active": changed_companion}
	if experimental:
		diagnostics.tactical_trial = effects
	if retain:
		diagnostics.retain_joint = extra
	if guard or position:
		diagnostics.terran_trial = trial
	if tracing:
		if joint_edit.has("added"):
			trace.joint_edits.added = joint_edit.added.duplicate(true)
			trace.joint_edits.removed = joint_edit.removed.duplicate(true)
		if distinct_threat_replaced:
			var reply: Array = opponent_candidates[trace.distinct_threats.slot].actions
			trace.distinct_threats.worst_ranks = []
			for rank in ranked.size():
				if ranked[rank].worst_response_actions == reply:
					trace.distinct_threats.worst_ranks.append(rank)
		diagnostics.replacement_trace = trace
	if not reply_trace.is_empty():
		diagnostics.reply = reply_trace
	if not value_trace.is_empty():
		diagnostics.value = value_trace
	return diagnostics


## Leave current holders and imminent entries to measured guard. Only
## visible units able to approach this turn can start the earlier warning.
static func _early_home(state: Dictionary, side: String, replies: Array) -> Dictionary:
	if not state.get("command_hexes", {}).has(side):
		return {}
	var home := PureStateCommandHexRules._cell_from_variant(state.command_hexes[side])
	var approaching := false
	var enemies := []
	for group in state.groups:
		if group.name == side:
			continue
		enemies.append_array(group.units)
		for unit in group.units:
			var distance := HexGrid.hex_distance(unit.cell[0], unit.cell[1], home.x, home.y)
			if distance < 2:
				return {}
			if distance == 2:
				for step in PureStateLegalActions.get_legal_actions(state, unit.unit_id):
					if TRIALS.safe_exit._moves(step) and HexGrid.hex_distance(step.end_point[0], step.end_point[1], home.x, home.y) == 1:
						approaching = true
						break
	if not approaching:
		return {}
	var threats := TRIALS.safe_exit._threats(state, enemies, replies)
	# A lethal single shot can be absent from the four modeled responses.
	for enemy in enemies:
		for shot in PureStateLegalActions.get_legal_actions(state, enemy.unit_id):
			if TRIALS.lead_shot._normal_shot(shot):
				threats.append({"early": {}, "late": TRIALS.lead_shot.Footprint.estimate(state, [shot])})
	return {"home": home, "threats": threats}


## After this move there is one approach during entry, then one action
## during the hold. A passive defender can move onto Command on that turn.
static func _can_return(state: Dictionary, next: Dictionary, orders: Array, warning: Dictionary) -> bool:
	var home: Vector2i = warning.home
	for order in orders:
		if not TRIALS.safe_exit._moves(order):
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, order.unit_id).unit
		var distance := HexGrid.hex_distance(order.end_point[0], order.end_point[1], home.x, home.y)
		if distance >= HexGrid.hex_distance(unit.cell[0], unit.cell[1], home.x, home.y):
			continue
		if TRIALS.safe_exit._worst_damage(warning.threats, unit, order) >= unit.health:
			continue
		var definition := TurnExecutionCore.get_unit_def(unit.def_path)
		var survivor := TurnExecutionCore.find_unit_by_id(next, unit.unit_id)
		if survivor.is_empty() or survivor.unit.health <= 0 or survivor.unit.cell != order.end_point:
			continue
		for key in definition.passive_action_keys:
			var hit := Actions.get_action_config(key)
			if hit.get("pattern") == "self" and hit.get("damage", 0) > 0 and distance <= 2:
				return true
		for key in definition.ability_action_keys:
			var shot := Actions.get_action_config(key)
			if shot.get("damage", 0) > 0 and shot.has("max_range") \
					and shot.get("energy_consumption", 0) <= survivor.unit.get("energy", 0) \
					and distance <= shot.max_range + 1 and distance >= shot.min_range - 1:
				return true
	return false


## Keep one direct shot alongside predicted movement. Leave the leading
## proposal and final guard row intact. Search decides whether to fire.
static func _direct_attack(state: Dictionary, side: String, candidates: Array) -> Dictionary:
	if candidates.size() < 3:
		return {}
	var lead: Dictionary = candidates.front()
	var replacement := {}
	var best := 0.0
	for index in lead.actions.size():
		var old: Dictionary = lead.actions[index]
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		for shot in PureStateLegalActions.get_legal_actions(state, old.unit_id):
			if not TRIALS.lead_shot._normal_shot(shot):
				continue
			var score := PureStatePlans._score_action(state, side, unit, shot)
			if score <= best or candidates.any(func(row): return shot in row.actions):
				continue
			if PureStatePlans._count_units_in_cells(state, side, [shot.end_point], true) == 0:
				continue
			best = score
			var orders: Array = lead.actions.duplicate()
			orders[index] = shot
			replacement = {
				"actions": orders,
				"intent": PureStatePlanIntents.classify_plan(state, side, orders),
				"proposal_score": lead.proposal_score - TRIALS.safe_exit._score(state, side, unit, old) + score,
				"objective_progress": lead.get("objective_progress", 0) - PureStatePlans._objective_progress_for_action(state, side, unit, old),
			}
	return replacement


## The retained shot inherits the leading row's other orders. If one walks
## into lethal fire, reuse a surviving alternative from the same search.
static func _protect_companion(state: Dictionary, side: String, attack: Dictionary, candidates: Array, replies: Array) -> bool:
	var enemies := []
	for group in state.groups:
		if group.name != side:
			enemies.append_array(group.units)
	var threats := TRIALS.safe_exit._threats(state, enemies, replies)
	for index in attack.actions.size():
		var old: Dictionary = attack.actions[index]
		if not TRIALS.safe_exit._moves(old):
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		if TRIALS.safe_exit._worst_damage(threats, unit, old) < unit.health:
			continue
		# Prefer holding the current position to another untested advance.
		var safe := {}
		for row in candidates:
			for order in row.actions:
				if order.unit_id != old.unit_id or TRIALS.safe_exit._worst_damage(threats, unit, order) >= unit.health:
					continue
				if safe.is_empty() or (TRIALS.safe_exit._moves(safe) and not TRIALS.safe_exit._moves(order)):
					safe = order
		if safe.is_empty():
			continue
		attack.actions[index] = safe
		attack.intent = PureStatePlanIntents.classify_plan(state, side, attack.actions)
		attack.proposal_score += TRIALS.safe_exit._score(state, side, unit, safe) \
				- TRIALS.safe_exit._score(state, side, unit, old)
		attack.objective_progress += PureStatePlans._objective_progress_for_action(state, side, unit, safe) \
				- PureStatePlans._objective_progress_for_action(state, side, unit, old)
		return true
	return false


## Reuse the original same-intent proposal without replacing any baseline plan.
static func _extra_joint(state: Dictionary, side: String, candidates: Array, choices: Dictionary) -> Dictionary:
	var proposed := candidates.duplicate()
	var event := {"eligible": false, "slot": -1, "reason": "no_slot"}
	var edit := PureStatePlans.try_joint_edit(state, side, proposed, choices, event)
	if not edit.has("added"):
		return {"reason": event.reason}
	return {"reason": "added", "plan": proposed[event.slot], "kind": edit.kind}


static func _evaluate_leaf(
	game_state: Dictionary,
	group_name: String,
	opponent_group_name: String,
	evaluator_mode: String,
	evaluator_settings: Dictionary
) -> Dictionary:
	if evaluator_mode == EVALUATOR_NEURAL:
		return PureStateNeuralEvaluator.evaluate_breakdown(
			game_state,
			group_name,
			opponent_group_name,
			evaluator_settings
		)
	return PureStateEvaluator.evaluate_breakdown(game_state, group_name)


static func _build_player_actions(
	game_state: Dictionary,
	group_name: String,
	own_actions: Array,
	opponent_group_name: String,
	opponent_actions: Array,
	fixed_other_group_actions: Dictionary
) -> Dictionary:
	var submitted: Dictionary = {}
	for group_variant in game_state.get("groups", []):
		if not (group_variant is Dictionary):
			continue
		var name := str(group_variant.get("name", ""))
		if not name.is_empty():
			submitted[name] = []

	for fixed_name_variant in fixed_other_group_actions.keys():
		var fixed_name := str(fixed_name_variant)
		if fixed_name == group_name or fixed_name == opponent_group_name:
			continue
		var fixed_actions = fixed_other_group_actions.get(fixed_name_variant, [])
		if fixed_actions is Array:
			submitted[fixed_name] = fixed_actions.duplicate(true)

	submitted[group_name] = own_actions.duplicate(true)
	submitted[opponent_group_name] = opponent_actions.duplicate(true)
	return submitted


static func _response_is_worse(a: Dictionary, b: Dictionary) -> bool:
	var a_eval := float(a.get("evaluation_score", 0.0))
	var b_eval := float(b.get("evaluation_score", 0.0))
	if not is_equal_approx(a_eval, b_eval):
		return a_eval < b_eval
	var a_proposal := float(a.get("opponent_proposal_score", 0.0))
	var b_proposal := float(b.get("opponent_proposal_score", 0.0))
	if not is_equal_approx(a_proposal, b_proposal):
		return a_proposal > b_proposal
	return _plan_signature(a.get("opponent_actions", [])) < _plan_signature(b.get("opponent_actions", []))


static func _own_result_before(a: Dictionary, b: Dictionary) -> bool:
	var a_worst := float(a.get("worst_case_score", 0.0))
	var b_worst := float(b.get("worst_case_score", 0.0))
	if not is_equal_approx(a_worst, b_worst):
		return a_worst > b_worst
	var a_complete := bool(a.get("average_complete", true))
	var b_complete := bool(b.get("average_complete", true))
	if a_complete != b_complete:
		return a_complete
	var a_average := float(a.get("average_score", 0.0))
	var b_average := float(b.get("average_score", 0.0))
	if not is_equal_approx(a_average, b_average):
		return a_average > b_average
	var a_proposal := float(a.get("proposal_score", 0.0))
	var b_proposal := float(b.get("proposal_score", 0.0))
	if not is_equal_approx(a_proposal, b_proposal):
		return a_proposal > b_proposal
	return _plan_signature(a.get("actions", [])) < _plan_signature(b.get("actions", []))


static func _has_group(game_state: Dictionary, group_name: String) -> bool:
	for group_variant in game_state.get("groups", []):
		if group_variant is Dictionary and str(group_variant.get("name", "")) == group_name:
			return true
	return false


static func _plan_signature(actions: Array) -> String:
	var parts: PackedStringArray = []
	for action_variant in actions:
		if not (action_variant is Dictionary):
			continue
		var action: Dictionary = action_variant
		parts.append("%08d|%s|%s|%s" % [
			int(action.get("unit_id", -1)),
			str(action.get("action_key", "")),
			str(action.get("end_point", [])),
			str(action.get("path", [])),
		])
	return ";".join(parts)


static func _empty_result(
	group_name: String,
	opponent_group_name: String,
	evaluator_mode: String = EVALUATOR_HANDWRITTEN
) -> Dictionary:
	return {
		"valid": false,
		"error": "",
		"evaluation_error": "",
		"evaluator": evaluator_mode,
		"group_name": group_name,
		"opponent_group_name": opponent_group_name,
		"own_base_source_candidates": 0,
		"own_source_candidates": 0,
		"counter_injected_source_candidates": 0,
		"counter_condition_cells": [],
		"opponent_source_candidates": 0,
		"own_candidates_considered": 0,
		"opponent_candidates_considered": 0,
		"own_candidate_intent_counts": {},
		"opponent_candidate_intent_counts": {},
		"simulations_run": 0,
		"pruned_candidates": 0,
		"elapsed_ms": 0.0,
		"neural_batch_evaluation": false,
		"neural_batch_calls": 0,
		"neural_batch_leaf_requests": 0,
		"neural_unique_runtime_states": 0,
		"neural_cache_hits": 0,
		"neural_runtime_ms": 0.0,
		"best_actions": [],
		"best_intent": "",
		"best_counter_conditioned": false,
		"best_counter_cells": [],
		"best_proposal_score": 0.0,
		"best_worst_case_score": 0.0,
		"best_average_score": 0.0,
		"best_worst_response_actions": [],
		"best_worst_response_intent": "",
		"best_worst_response_proposal_score": 0.0,
		"best_worst_evaluation_breakdown": {},
		"best_worst_next_state": {},
		"best_worst_recording": {},
		"ranked_results": [],
	}


# Both sides propose independently from the same simulated position. The
# one-turn replay stays at the root even when the score includes a second ply.
static func _continue_threat(
	state: Dictionary, own: String, enemy: String, depth: Dictionary
) -> Dictionary:
	if state.has("turn_outcome") or not PureStateCommandHexRules.elimination_outcome(state, own, enemy).is_empty():
		return {}
	var orders := {}
	var capture := false
	for side in [own, enemy]:
		var other := enemy if side == own else own
		var holders := PureStateCommandHexRules.occupants_on_enemy_command(
			state, side, other, state.get("command_hexes", {})
		)
		capture = capture or not holders.is_empty()
		var plans := PureStatePlans.get_candidate_plans(state, side, 1, 1)
		orders[side] = plans[0].actions if not plans.is_empty() else []
		# Prefer staying put over voluntarily abandoning a potential win.
		for action in orders[side].duplicate():
			if action.unit_id in holders and Actions.get_action_config(action.action_key).type == "move":
				orders[side].erase(action)
	if capture:
		depth.capture += 1
	elif _threatens_kill(state, orders):
		depth.lethal += 1
	else:
		return {}
	if not depth.fits:
		depth.budget_skips += 1
		return {}
	var turn := PureStateSimulator.simulate_turn(state, orders)
	depth.continued += 1
	var result := PureStateEvaluator.evaluate_breakdown(turn.next_state, own)
	result["continuation_orders"] = orders
	return result


# Conservative estimate against current locations. Only the simulator decides
# whether the predicted joint damage actually kills after movement and effects.
static func _threatens_kill(state: Dictionary, orders: Dictionary) -> bool:
	for side in state.groups:
		var damage := preload("res://src/simulation/damage_footprint.gd").estimate(state, orders[side.name])
		for target in state.groups:
			if target.name == side.name:
				continue
			for unit in target.units:
				var cell := Vector2i(unit.cell[0], unit.cell[1])
				if unit.health > 0 and damage.get(cell, 0) >= unit.health:
					return true
	return false


## E05 only. Keep at least one candidate with enough estimated damage to
## intercept a visible Command holder. Actual damage still requires simulation.
static func _insertion_slot(view: Dictionary, side: String, other: String, candidates: Array) -> int:
	const Damage = preload("res://src/simulation/damage_footprint.gd")
	var last := candidates.size() - 1
	var holders := PureStateCommandHexRules.occupants_on_enemy_command(view, other, side, view.command_hexes)
	if holders.is_empty():
		return last
	var home: Array = view.command_hexes[side]
	var cell := Vector2i(home[0], home[1])
	var hp: int = TurnExecutionCore.find_unit_by_id(view, holders.front()).unit.health
	for index in range(last, -1, -1):
		if Damage.estimate(view, candidates[index].actions).get(cell, 0) < hp:
			return index
	return last if last > 0 else -1


## Keep one stationary order for the current holder if the entire beam
## departs. Preserve the leading plan and final defensive slot. The ordinary
## simulator decides whether this hold survives the simultaneous replies.
static func _hold_candidate(state: Dictionary, side: String, other: String, candidates: Array, survive_hold := false) -> Dictionary:
	if candidates.size() < 3 or state.get("observer_group") != side:
		return {}
	var ids := PureStateCommandHexRules.occupants_on_enemy_command(state, side, other, state.get("command_hexes", {}))
	if ids.is_empty():
		return {}
	for id in ids:
		var hp := int(TurnExecutionCore.find_unit_by_id(state, id).unit.health) if survive_hold else 0
		for row in candidates:
			if not row.actions.any(func(a): return a.unit_id == id and not _can_hold(a.action_key, hp, survive_hold)):
				return {}

	var lead: Dictionary = candidates.front()
	for index in lead.actions.size():
		var old: Dictionary = lead.actions[index]
		if old.unit_id not in ids:
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(state, old.unit_id).unit
		var best := {}
		var score := -INF
		for action in PureStateLegalActions.get_legal_actions(state, old.unit_id):
			if not _can_hold(action.action_key, unit.get("health", 0), survive_hold):
				continue
			var value := PureStatePlans._score_action(state, side, unit, action)
			if value > score:
				best = action
				score = value
		if best.is_empty():
			continue
		var orders: Array = lead.actions.duplicate()
		orders[index] = best
		return {
			"actions": orders,
			"intent": PureStatePlanIntents.classify_plan(state, side, orders),
			"proposal_score": lead.proposal_score - TRIALS.safe_exit._score(state, side, unit, old) + score,
			"objective_progress": lead.get("objective_progress", 0) - PureStatePlans._objective_progress_for_action(state, side, unit, old),
		}
	return {}


## Check guaranteed self-cost only. Opposing damage still belongs to simulation.
static func _can_hold(key: String, hp: int, survive_hold: bool) -> bool:
	var config := Actions.get_action_config(key)
	if config.get("type", "") in TurnExecutionCore.MOVE_TYPES:
		return false
	if not survive_hold:
		return true
	if config.is_empty():
		return false
	if config.type == "spawn":
		return int(config.get("spawn_self_damage_amount", 0)) < hp
	return not config.get("self_damage", false) or int(config.get("self_damage_amount", 999)) < hp
