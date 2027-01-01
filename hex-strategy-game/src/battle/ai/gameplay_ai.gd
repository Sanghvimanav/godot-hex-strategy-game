extends RefCounted
class_name GameplayAI
## Canonical pure-state action-selection entry point.
##
## Live seats use plan_turn to project observations before search. Offline replay
## and self-play can supply a frozen input to choose_actions. The handwritten
## evaluator remains the default.

const PureStateOpponentResponseSearch = preload("res://src/simulation/pure_state_opponent_response_search.gd")
const PureStatePolicyExploration = preload("res://src/simulation/pure_state_policy_exploration.gd")
const PureStateNeuralEvaluator = preload("res://src/simulation/pure_state_neural_evaluator.gd")

const POLICY_OPPONENT_RESPONSE := "opponent_response"
const EVALUATOR_HANDWRITTEN := "handwritten"
const EVALUATOR_NEURAL := "neural"

const DEFAULT_SETTINGS := {
	"selective_depth": false,
	"joint_edits": false,
	"distinct_threats": false,
	"policy": POLICY_OPPONENT_RESPONSE,
	"evaluator": EVALUATOR_HANDWRITTEN,
	"evaluator_settings": {},
	"own_max_actions_per_unit": PureStateOpponentResponseSearch.DEFAULT_OWN_MAX_ACTIONS_PER_UNIT,
	"own_max_plans": PureStateOpponentResponseSearch.DEFAULT_OWN_MAX_PLANS,
	"opponent_max_actions_per_unit": PureStateOpponentResponseSearch.DEFAULT_OPPONENT_MAX_ACTIONS_PER_UNIT,
	"opponent_max_plans": PureStateOpponentResponseSearch.DEFAULT_OPPONENT_MAX_PLANS,
	"fixed_other_group_actions": {},
	"exploration_profile": PureStatePolicyExploration.PROFILE_GREEDY,
	"exploration_seed": 0,
}


var _match_id := ""
var _observer := ""
var _last_turn := -1
var _last_seen := {}
var _tracks := {}


## Live play uses one instance per seat. Research can still replay a frozen
## pre-turn input directly with choose_actions.
func plan_turn(
	world: Dictionary, match_id: String, turn_number: int,
	group_name: String, opponent_group_name: String, settings: Dictionary = {}
) -> Dictionary:
	var started := Time.get_ticks_usec()
	var observation := observe(world, match_id, turn_number, group_name, settings)
	if settings.get("fog_guard", false) or settings.get("measured_guard", false):
		observation["turn_number"] = turn_number
	# Only offline analysis can pin another side's submitted actions.
	var live_settings := settings.duplicate()
	live_settings.erase("fixed_other_group_actions")
	var result := choose_actions(observation, group_name, opponent_group_name, live_settings)
	result["observation"] = observation
	if result.valid and live_settings.get("vanguard_depth", false):
		return refine_vanguard(result, group_name, opponent_group_name, started)
	return result


## Keep the seat's observation history and only refine completed root plans.
static func refine_vanguard(base: Dictionary, side: String, other: String, started: int,
		cancelled := Callable(), replay_poll := -1, synthetic_trace: Variant = null) -> Dictionary:
	const Depth = preload("res://tools/vanguard_depth.gd")
	const Strength = preload("res://tools/vanguard_strength.gd")
	var polls := [0]
	var stop := func() -> bool:
		polls[0] += 1
		# Saved decisions replay the recorded stop poll independently of device speed.
		if replay_poll >= 0:
			return replay_poll > 0 and polls[0] >= replay_poll
		return Time.get_ticks_usec() - started >= Strength.LIMIT_US - Strength.RESERVE_US \
			or (cancelled.is_valid() and cancelled.call())
	var refined := Depth.refine(base.observation, side, other, base, stop,
			synthetic_trace if replay_poll >= 0 else null)
	if not refined.valid:
		return refined
	var d: Dictionary = base.diagnostics
	d.depth = refined.diagnostics.depth
	d.depth.deadline_poll = polls[0] if d.depth.stop == "deadline" else 0
	d.base_actions = base.actions
	d.base_simulations = d.simulations_run
	d.simulations_run += d.depth.total_simulations
	d.elapsed_ms = (Time.get_ticks_usec() - started) / 1000.0
	base.actions = refined.actions
	d.selected_actions = refined.actions.duplicate(true)
	return base


## Only the resolved turn's observer-filtered feedback may mutate this seat.
func confirm_eliminations(ids: Array) -> void:
	for id in ids:
		_last_seen.erase(id)
		_tracks.erase(id)


func observe(world: Dictionary, match_id: String, turn_number: int, group_name: String, settings: Dictionary = {}) -> Dictionary:
	var observation := _player_view(world, group_name)
	if match_id != _match_id or group_name != _observer or turn_number < _last_turn:
		_last_seen.clear()
		_tracks.clear()
	_match_id = match_id
	_observer = group_name
	_last_turn = turn_number
	# Remember observations only. A sighting cannot occupy cells, capture an
	# objective, or restrict movement in a later hypothetical turn.
	for side in observation.groups:
		if side.name == group_name:
			continue
		for unit in side.units:
			_last_seen[unit.unit_id] = {"turn": turn_number, "unit": unit.duplicate(true)}
	observation["last_seen"] = _last_seen.duplicate(true)
	if settings.get("hidden_memory", false):
		observation.turn_number = turn_number
		# Only explicitly public deployment data for this seat. Never infer
		# missing units or positions from the authoritative starting groups.
		if turn_number == 1:
			var roster := []
			for known in world.get("public_enemies", {}).get(group_name, []):
				var entry := {"unit_id": int(known.unit_id), "def_path": known.def_path}
				if known.has("cell"):
					entry.cell = known.cell.duplicate()
				roster.append(entry)
			observation.public_enemies = roster
		_tracks = preload("res://src/simulation/hidden_memory.gd").advance(observation, _tracks)
		observation.tracks = _tracks.duplicate(true)
	return observation


static func _player_view(world: Dictionary, observer: String) -> Dictionary:
	var visible := {}
	for group in world.groups:
		if group.name != observer:
			continue
		for unit in group.units:
			if not unit.get("is_active", true) or unit.health <= 0:
				continue
			var definition := load(unit.def_path) as UnitDefinition
			if definition != null:
				HexGrid.add_sight(visible, unit.cell[0], unit.cell[1], definition.sight_range)

	var view := {"observer_group": observer, "groups": [], "tile_resources": {}}
	# Generated scenario IDs encode deployment seeds, which can also affect
	# exploration hashes even when two visible boards are identical.
	for key in ["hex_radius", "command_hexes"]:
		if world.has(key):
			view[key] = world[key]
	for key in world.get("tile_resources", {}):
		if HexGrid.is_visible_cell(visible, key):
			view.tile_resources[key] = world.tile_resources[key]
	for group in world.groups:
		var own: bool = group.name == observer
		var side := {"name": group.name, "units": [], "resources": group.get("resources", {}) if own else {}}
		for unit in group.units:
			if not unit.get("is_active", true) or unit.health <= 0:
				continue
			if not own and not HexGrid.is_visible_cell(visible, HexGrid.get_cell_key(unit.cell[0], unit.cell[1])):
				continue
			var seen := {}
			for key in ["unit_id", "cell", "def_path", "health", "max_health", "energy", "max_energy", "is_active", "effects"]:
				if unit.has(key):
					seen[key] = unit[key]
			side.units.append(seen)
		view.groups.append(side)
	return view.duplicate(true)


static func choose_actions(
	game_state: Dictionary,
	group_name: String,
	opponent_group_name: String,
	settings: Dictionary = {},
	should_stop := Callable()
) -> Dictionary:
	var resolved := resolve_settings(settings)
	var policy := str(resolved.get("policy", ""))
	var evaluator := str(resolved.get("evaluator", ""))
	var exploration_profile := str(resolved.get("exploration_profile", PureStatePolicyExploration.PROFILE_GREEDY))
	var exploration_seed := int(resolved.get("exploration_seed", 0))

	if policy != POLICY_OPPONENT_RESPONSE:
		return _invalid_result("unsupported_policy", resolved)
	if evaluator not in [EVALUATOR_HANDWRITTEN, EVALUATOR_NEURAL]:
		return _invalid_result("unsupported_evaluator", resolved)
	if not PureStatePolicyExploration.is_supported_profile(exploration_profile):
		return _invalid_result("unsupported_exploration_profile", resolved)

	var evaluator_settings_variant = resolved.get("evaluator_settings", {})
	if not (evaluator_settings_variant is Dictionary):
		return _invalid_result("invalid_evaluator_settings", resolved)
	var evaluator_settings: Dictionary = evaluator_settings_variant
	if evaluator == EVALUATOR_NEURAL and str(evaluator_settings.get("checkpoint_path", "")).is_empty():
		return _invalid_result("neural_checkpoint_required", resolved)

	var fixed_actions_variant = resolved.get("fixed_other_group_actions", {})
	if not (fixed_actions_variant is Dictionary):
		return _invalid_result("invalid_fixed_other_group_actions", resolved)
	var fixed_actions: Dictionary = fixed_actions_variant

	var search := PureStateOpponentResponseSearch.search(
		game_state,
		group_name,
		opponent_group_name,
		int(resolved.get("own_max_actions_per_unit", 0)),
		int(resolved.get("own_max_plans", 0)),
		int(resolved.get("opponent_max_actions_per_unit", 0)),
		int(resolved.get("opponent_max_plans", 0)),
		fixed_actions,
		evaluator,
		evaluator_settings,
		resolved,
		should_stop
	)
	if not bool(search.get("valid", false)):
		var search_error := str(search.get("error", ""))
		var decision_error := "evaluation_failed" if search_error == "evaluation_failed" else "decision_failed"
		return _invalid_result(decision_error, resolved, search)

	var selection := PureStatePolicyExploration.select_result(
		search,
		game_state,
		group_name,
		exploration_profile,
		exploration_seed
	)
	if selection.is_empty():
		return _invalid_result("exploration_selection_failed", resolved, search)
	var actions: Array = (selection.get("actions", []) as Array).duplicate(true)
	var diagnostics := search.duplicate(true)
	diagnostics["selected_actions"] = actions.duplicate(true)
	if diagnostics.has("replacement_trace"):
		_finish_replacement_trace(diagnostics, selection)
	diagnostics["exploration"] = selection.duplicate(true)

	return {
		"valid": true,
		"error": "",
		"actions": actions,
		"policy": policy,
		"evaluator": evaluator,
		"settings": resolved.duplicate(true),
		"diagnostics": diagnostics,
	}


## Project only completed work, including the policy's actual (possibly non-greedy) choice.
static func _finish_replacement_trace(diagnostics: Dictionary, selection: Dictionary) -> void:
	var trace: Dictionary = diagnostics.replacement_trace
	trace.generated = {
		"own": diagnostics.own_source_candidates,
		"opponent": diagnostics.opponent_source_candidates,
	}
	trace.considered = {
		"own": diagnostics.own_candidates_considered,
		"opponent": diagnostics.opponent_candidates_considered,
	}
	trace.simulations_run = diagnostics.simulations_run
	trace.ranked = []
	for row in diagnostics.ranked_results:
		trace.ranked.append({
			"actions": row.actions.duplicate(true),
			"proposal_score": row.proposal_score,
			"worst_case_score": row.worst_case_score,
			"average_score": row.average_score,
			"pruned": row.pruned,
			"worst_response_actions": row.worst_response_actions.duplicate(true),
		})
	trace.selected_rank = selection.selected_rank
	trace.selected_actions = selection.actions.duplicate(true)
	trace.selected_score = selection.selected_worst_case_score
	if trace.has("distinct_threats"):
		trace.distinct_threats.worst_for_selected = selection.selected_rank in trace.distinct_threats.get("worst_ranks", [])
	if trace.has("joint_edits"):
		trace.joint_edits.selected = trace.joint_edits.replaced and diagnostics.joint_edit.added == selection.actions


static func resolve_settings(overrides: Dictionary = {}) -> Dictionary:
	var resolved := DEFAULT_SETTINGS.duplicate(true)
	for key_variant in overrides.keys():
		resolved[key_variant] = overrides[key_variant]
	return resolved


static func handwritten_settings(
	own_max_actions_per_unit: int,
	own_max_plans: int,
	opponent_max_actions_per_unit: int,
	opponent_max_plans: int
) -> Dictionary:
	return resolve_settings({
		"own_max_actions_per_unit": own_max_actions_per_unit,
		"own_max_plans": own_max_plans,
		"opponent_max_actions_per_unit": opponent_max_actions_per_unit,
		"opponent_max_plans": opponent_max_plans,
	})


static func neural_settings(
	own_max_actions_per_unit: int,
	own_max_plans: int,
	opponent_max_actions_per_unit: int,
	opponent_max_plans: int,
	checkpoint_path: String = PureStateNeuralEvaluator.DEFAULT_CHECKPOINT_PATH,
	evaluator_overrides: Dictionary = {}
) -> Dictionary:
	var evaluator_settings := {
		"checkpoint_path": checkpoint_path,
	}
	for key_variant in evaluator_overrides.keys():
		evaluator_settings[key_variant] = evaluator_overrides[key_variant]
	return resolve_settings({
		"evaluator": EVALUATOR_NEURAL,
		"evaluator_settings": evaluator_settings,
		"own_max_actions_per_unit": own_max_actions_per_unit,
		"own_max_plans": own_max_plans,
		"opponent_max_actions_per_unit": opponent_max_actions_per_unit,
		"opponent_max_plans": opponent_max_plans,
	})


static func _invalid_result(
	error: String,
	settings: Dictionary,
	diagnostics: Dictionary = {}
) -> Dictionary:
	return {
		"valid": false,
		"error": error,
		"actions": [],
		"policy": str(settings.get("policy", "")),
		"evaluator": str(settings.get("evaluator", "")),
		"settings": settings.duplicate(true),
		"diagnostics": diagnostics.duplicate(true),
	}
