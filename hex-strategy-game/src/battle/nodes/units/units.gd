class_name UnitsContainer
extends Node2D

const BattlePhase = preload("res://src/battle/battle_phase.gd")
const LlmPlanningSnapshot = preload("res://src/llm_ai/llm_planning_snapshot.gd")
const LlmPlanningPrompts = preload("res://src/llm_ai/llm_planning_prompts.gd")
const LlmPlanningResponseParser = preload("res://src/llm_ai/llm_planning_response_parser.gd")
const LlmPlanningPayloadLog = preload("res://src/llm_ai/llm_planning_payload_log.gd")
const DrillScriptAI = preload("res://src/battle/ai/drill_script_ai.gd")
const UNIT_SCENE := preload("res://src/unit/unit.tscn")
const MAX_REPLAY_TURN_HISTORY: int = 8

signal submission_changed(detail: String)
var _submission_attempt := 0
var _ready_groups: Array = []
var _submission_error := ""

signal turn_committed(result: TurnResult)
signal turn_presented

var playback := TurnPlayback.new()
var opening: MatchOpening
var match_session: MatchSession
var groups: Array = []
var ai_group_names: Array[String] = []
## Drill training: group_name -> script_name. These groups are auto-planned by DrillScriptAI.
var drill_scripted_groups: Dictionary = {}
## Local human seat: faction group name. In multiplayer, only this group's units are controlled.
## In single-player, set to the human faction so fog-of-war and resource UI match that seat (same as MP).
var _last_server_state := {}
var multiplayer_my_group: String = ""
var battle_phase: BattlePhase.Phase = BattlePhase.Phase.PLANNING
var planning_unit_index: int = 0
var current_unit: Unit
var current_acs: Array  # Array of { ac: ActionInstance, is_move: bool }
var selected_action_key: String = ""
var turn_number: int = 1

var replay_turn_history: Array = []  # [{ turn: int, view: Dictionary }]
var replaying := false
var replay_terminal := false
## Every executed turn for the whole match (not capped); used for post-game LLM. Replay UI still uses replay_turn_history (last MAX_REPLAY_TURN_HISTORY).
var match_full_turn_history: Array = []
var _recent_by_group := {}
var _kills_by_group := {}

var offline_match: Node

## Phase 2 LLM: legal option tables for current planning phase (unit_id -> Array of {ac, is_move}).
var _llm_option_tables: Dictionary = {}
var _llm_http: HTTPRequest
var _llm_openai: LlmOpenAiClient
var _llm_batch_running: bool = false
var _llm_batch_generation: int = 0
## Drill LLM-vs-LLM: separate HTTP node, client, and state so both batches can run concurrently.
var _drill_llm_http: HTTPRequest
var _drill_llm_openai: LlmOpenAiClient
var _drill_llm_running: bool = false
var _drill_llm_group_planned: Dictionary = {}  # group_name -> bool
## Responses API only: last successful response id for previous_response_id chaining across planning turns.
var _llm_previous_response_id: String = ""
## Set true when at least one AI action was applied from a validated LLM choice this match (Phase 3 gate).
var match_had_llm_validated_plan: bool = false
var _ai_initial_enemy_count: int = 0
## Last-known enemy positions per perspective group. Keys: group_name -> {unit_id -> {cell, name, def_path, turn_seen}}.
## Initialized from scenario starting positions; updated each planning turn when enemies are visible.
var _ai_last_known_enemies: Dictionary = {}

func _ready() -> void:
	_llm_http = HTTPRequest.new()
	_llm_http.name = "LlmHttpRequest"
	add_child(_llm_http)
	_drill_llm_http = HTTPRequest.new()
	_drill_llm_http.name = "DrillLlmHttpRequest"
	add_child(_drill_llm_http)
	_llm_openai = LlmOpenAiClient.new()
	_drill_llm_openai = LlmOpenAiClient.new()
	_refresh_groups()
	EventBus.execute_turn_requested.connect(_on_execute_turn_requested)
	EventBus.replay_turn_requested.connect(_on_replay_turn_requested)
	EventBus.unit_pick_requested.connect(_on_unit_pick_requested)
	EventBus.action_key_selected.connect(_on_action_key_selected)
	EventBus.llm_retry_requested.connect(_on_llm_retry_requested)

func _on_action_key_selected(action_key: String) -> void:
	if battle_phase != BattlePhase.Phase.PLANNING:
		return
	selected_action_key = action_key
	_build_combined_acs()
	# Auto-commit if exactly one option and it's a self-target (e.g. Rest) - no tile click needed
	if current_unit and current_acs.size() == 1:
		var entry = current_acs[0]
		if HexGrid.cell_equal(entry.ac.end_point, current_unit.cell):
			_store_planned_action(current_unit, entry.ac, entry.is_move)
			_advance_planning()
			selected_action_key = ""
			EventBus.action_key_selected.emit("")

func can_execute_turn() -> bool:
	return (
		battle_phase == BattlePhase.Phase.PLANNING and not _llm_batch_running and not playback.is_playing()
		and (match_session == null or not match_session.closed)
		and (offline_match == null or offline_match.outcome.is_empty())
		and _all_units_have_planned_action()
	)

func _on_execute_turn_requested() -> void:
	if not can_execute_turn():
		return
	if MultiplayerState.is_multiplayer:
		_submit_actions_to_server()
		return
	_execute_planned_actions()

func _refresh_groups() -> void:
	groups.clear()
	for child in get_children():
		if child is Node2D:
			groups.append(child)


## Populate _ai_last_known_enemies from scenario starting positions so every group
## has a starting picture of where all other groups' units begin.
func _init_last_known_enemies() -> void:
	_ai_last_known_enemies.clear()
	var all_group_names: Array[String] = []
	for g in groups:
		all_group_names.append(str(g.name))
	for observer_name in all_group_names:
		var known: Dictionary = {}
		for g in groups:
			if str(g.name) == observer_name:
				continue
			for child in g.get_children():
				if not (child is Unit and child.is_active):
					continue
				var u: Unit = child
				var uid: int = LlmPlanningSnapshot._stable_unit_id(u)
				var ability_keys: Array = []
				if u.def:
					for ak in u.def.ability_action_keys:
						ability_keys.append(str(ak))
				known[uid] = {
					"cell": Vector2(u.cell.x, u.cell.y),
					"name": u.def.name if u.def else "unit",
					"def_path": u.def.resource_path if u.def else "",
					"health": u.health,
					"max_health": u.max_health,
					"ability_action_keys": ability_keys,
					"turn_seen": 0,
				}
		_ai_last_known_enemies[observer_name] = known


## Update last-known positions for a given observer group from a list of currently visible enemies.
## Called by the snapshot builder when computing visibility.
func update_last_known_enemies_for_group(observer_group: String, visible_enemies: Array) -> void:
	if not _ai_last_known_enemies.has(observer_group):
		_ai_last_known_enemies[observer_group] = {}
	var known: Dictionary = _ai_last_known_enemies[observer_group]
	for entry in visible_enemies:
		if not (entry is Dictionary):
			continue
		var uid: int = int(entry.get("unit_id", 0))
		if uid == 0:
			continue
		var cell_arr: Array = entry.get("cell", []) as Array
		var upd: Dictionary = {
			"cell": Vector2(int(cell_arr[0]) if cell_arr.size() >= 1 else 0,
							int(cell_arr[1]) if cell_arr.size() >= 2 else 0),
			"name": str(entry.get("name", "unit")),
			"def_path": str(entry.get("def", "")),
			"health": int(entry.get("health", 0)),
			"max_health": int(entry.get("max_health", 0)),
			"turn_seen": turn_number,
		}
		var vis_keys: Array = entry.get("ability_action_keys", []) as Array
		if not vis_keys.is_empty():
			upd["ability_action_keys"] = vis_keys
		known[uid] = upd


## Returns last-known enemy entries that are NOT in the currently visible set.
func get_nonvisible_known_enemies(observer_group: String, visible_unit_ids: Dictionary) -> Array:
	var result: Array = []
	var known: Dictionary = _ai_last_known_enemies.get(observer_group, {})
	for uid in known:
		if visible_unit_ids.has(uid):
			continue
		var entry: Dictionary = known[uid]
		var out_entry: Dictionary = {
			"unit_id": int(uid),
			"cell": [int(entry.cell.x), int(entry.cell.y)],
			"name": str(entry.get("name", "unit")),
			"def": str(entry.get("def_path", "")),
			"health": int(entry.get("health", 0)),
			"max_health": int(entry.get("max_health", 0)),
			"turn_last_seen": int(entry.get("turn_seen", 0)),
			"source": "last_known",
		}
		var stored_keys: Array = entry.get("ability_action_keys", []) as Array
		if not stored_keys.is_empty():
			out_entry["ability_action_keys"] = stored_keys
		result.append(out_entry)
	return result


func _apply_effects_from_state(unit: Unit, effects_data: Array) -> void:
	unit.active_effects.clear()
	for effect_dict in effects_data:
		if effect_dict is Dictionary:
			unit.active_effects.append(UnitEffect.from_dict(effect_dict))

## Apply a scenario: clear group children and spawn units from scenario spec.
func apply_scenario(scenario: Dictionary) -> void:
	if scenario.is_empty():
		return
	drill_scripted_groups.clear()
	var drill_config: Dictionary = scenario.get("drill", {})
	if not drill_config.is_empty():
		var scripted: Dictionary = drill_config.get("scripted_groups", {})
		for gname in scripted:
			drill_scripted_groups[str(gname)] = str(scripted[gname])
	opening = MatchOpening.new(scenario)
	var state := opening.state()
	var arena: Dictionary = scenario.get("arena_playtest", {})
	var competitive := bool(arena.get("enabled", false))
	match_session = MatchSession.new(state, opening.match_id, opening.instance_id,
		int(arena.get("max_turns", 12)) if competitive else 0,
		competitive or scenario.get("offline_opponent", false))
	# Keep visual tile colors and seat choice out of the generated Arena state.
	if scenario.has("tile_resources"):
		state.tile_resources = scenario.tile_resources
	_render_state(state, scenario.groups)
	_ai_initial_enemy_count = 0
	for group in groups:
		if group.name in ai_group_names:
			continue
		for child in group.get_children():
			if child is Unit:
				_ai_initial_enemy_count += 1
	_init_last_known_enemies()

## Build board from server game state (multiplayer). Sets unit_id on each unit for submit_actions.
func apply_multiplayer_state(state: Dictionary) -> void:
	if state.is_empty():
		return
	_last_server_state = state.duplicate(true)
	_render_state(state, state.groups)


func _render_state(state: Dictionary, seats: Array) -> void:
	var hex_map := get_parent().get_node_or_null("hex_map") if get_parent() else null
	if hex_map and hex_map.has_method("apply_opening"):
		hex_map.apply_opening(state, self)
	ai_group_names.clear()
	for seat in seats:
		if seat.get("ai", false):
			ai_group_names.append(seat.name)
	for g in state.groups:
		var group_name: String = str(g.get("name", ""))
		var group_node := get_node_or_null(group_name)
		if group_node == null:
			group_node = Node2D.new()
			group_node.name = group_name
			group_node.y_sort_enabled = true
			add_child(group_node)
		group_node.set_meta("resource_inventory", g.get("resources", {}).duplicate(true))
		for c in group_node.get_children():
			group_node.remove_child(c)
			c.queue_free()
		for u_spec in g.get("units", []):
			add_display_unit(group_name, u_spec)
	_refresh_groups()

func add_display_unit(group_name: String, spec: Dictionary) -> Unit:
	if spec.get("def_path", "").is_empty():
		return null
	var definition := load(spec.def_path) as UnitDefinition
	if not definition:
		return null
	var unit := UNIT_SCENE.instantiate() as Unit
	unit.def = definition
	unit.starting_cell = Vector2i(spec.cell[0], spec.cell[1])
	unit.initial_stats = spec.duplicate(true)
	unit.set_meta("unit_id", int(spec.get("unit_id", 0)))
	_apply_effects_from_state(unit, spec.get("effects", []))
	get_node(group_name).add_child(unit)
	return unit


func matches_display_state(state: Dictionary) -> bool:
	var expected := 0
	for side in state.groups:
		var group := get_node_or_null(side.name)
		if not group or group.get_meta("resource_inventory", {}) != side.get("resources", {}):
			return false
		for spec in side.units:
			var actor := display_unit(spec.unit_id)
			if not actor or actor.get_parent() != group or not actor.matches_display(spec):
				return false
			expected += 1
	if get_all_units().size() != expected:
		return false
	var map := get_parent().get_node_or_null("hex_map")
	if map and map.has_method("get_tile_resource_state"):
		var tiles: Dictionary = map.get_tile_resource_state()
		var recorded: Dictionary = state.get("tile_resources", {})
		if MultiplayerState.is_multiplayer and tiles.size() != recorded.size():
			return false
		for key in recorded:
			var entry = recorded[key]
			if not tiles.has(key):
				return false
			if entry is Dictionary:
				for field in ["amount", "max_amount", "resource_type"]:
					if entry.has(field) and tiles[key].get(field) != entry[field]:
						return false
			elif tiles[key].amount != entry:
				return false
	return true


## Render a checkpoint without advancing the match or touching the draft.
func apply_display_state(state: Dictionary) -> void:
	var groups_ser: Array = state.get("groups", [])
	for g in groups_ser:
		var group_name: String = str(g.get("name", ""))
		var group_node = get_node_or_null(group_name)
		if group_node == null:
			continue
		group_node.set_meta("resource_inventory", g.get("resources", {}).duplicate(true))
		var live_units := {}
		for u_spec in g.get("units", []):
			var unit_id: int = int(u_spec.get("unit_id", 0))
			var cell_arr: Array = u_spec.get("cell", [0, 0])
			var cell: Vector2i = Vector2i(int(cell_arr[0]), int(cell_arr[1])) if cell_arr.size() >= 2 else Vector2i.ZERO
			var health: int = int(u_spec.get("health", 0))
			var energy: int = int(u_spec.get("energy", 0))
			var effects_data: Array = u_spec.get("effects", [])
			var found: bool = false
			for child in group_node.get_children():
				if not child is Unit:
					continue
				if not child.has_meta("unit_id") or child.get_meta("unit_id") != unit_id:
					continue
				if child.def.resource_path != u_spec.get("def_path", child.def.resource_path) \
						or child.max_health != u_spec.get("max_health", child.max_health) \
						or child.max_energy != u_spec.get("max_energy", child.max_energy):
					continue
				live_units[child] = true
				if not child.is_active and health > 0:
					# Undo a predicted death. The fog refresh below still governs enemy visibility.
					child.restore_state(Vector2(cell), health, energy, effects_data)
					found = true
					break
				child.global_position = Navigation.cell_to_world(Vector2(cell.x, cell.y), true)
				if child.health != health:
					child.health = health
					child.cancel_animation()
				child.visible = true
				child.energy = energy
				if child.energy_bar and child.max_energy > 0:
					child.energy_bar.update_value(energy)
				_apply_effects_from_state(child, effects_data)
				found = true
				break
			if not found:
				live_units[add_display_unit(group_name, u_spec)] = true
		# Remove units no longer in server state (dead)
		var to_remove: Array[Node] = []
		for child in group_node.get_children():
			if not child is Unit:
				continue
			if not live_units.has(child):
				to_remove.append(child)
		for node in to_remove:
			group_node.remove_child(node)
			node.queue_free()
	var hex_map_for_resources = get_parent().get_node_or_null("hex_map")
	if hex_map_for_resources and hex_map_for_resources.has_method("apply_tile_resource_state"):
		var tile_resources = state.get("tile_resources", {})
		if tile_resources is Dictionary:
			hex_map_for_resources.apply_tile_resource_state(tile_resources)
	refresh_display_fog()


func apply_sight_transition(event: Dictionary) -> bool:
	var unit := display_unit(event.unit_id)
	if event.event == "appear":
		return unit == null and add_display_unit(event.group, event.unit) != null
	if unit == null:
		return false
	unit.cancel_animation()
	unit.get_parent().remove_child(unit)
	unit.queue_free()
	return true


func refresh_display_fog() -> void:
	var hex_map_node = get_parent().get_node_or_null("hex_map")
	if hex_map_node and hex_map_node.has_method("refresh_fog"):
		hex_map_node.refresh_fog()


func apply_server_state(state: Dictionary) -> void:
	_last_server_state = state.duplicate(true)
	apply_display_state(state)
	turn_number = int(state.get("turn", 1))
	if state.get("phase") == "terminal":
		_clear_all_planned_actions()
		show_multiplayer_verdict(state.get("outcome", {}))
		return
	if match_session == null or not match_session.closed:
		EventBus.turn_changed.emit(turn_number)
	_clear_all_planned_actions()
	if match_session == null or not match_session.closed:
		_begin_planning(state.get("ready_groups", []))

func show_multiplayer_verdict(outcome: Dictionary) -> void:
	battle_phase = BattlePhase.Phase.TERMINAL
	replay_terminal = true
	var winner: String = outcome.get("winner", "")
	var detail := "Draw" if outcome.get("draw", false) else "Game over"
	if outcome.get("status") == "turn_limit":
		detail = "Turn limit reached"
	if not winner.is_empty():
		detail = "%s wins" % winner.capitalize()
	submission_changed.emit(detail)


func _submission_scope() -> Dictionary:
	var state := MultiplayerState.pending_battle_state
	for group in state.get("groups", []):
		if group.name == multiplayer_my_group:
			return {
				game_id = state.game_id, instance_id = state.instance_id, turn = turn_number,
				group = multiplayer_my_group, player_id = group.player_id, attempt = _submission_attempt
			}
	return {}


func _publish_submission_status() -> void:
	var lines: Array[String] = []
	if not _ready_groups.is_empty():
		lines.append("Ready · " + ", ".join(_ready_groups))
	if not _submission_error.is_empty():
		lines.append(_submission_error)
	submission_changed.emit("\n".join(lines))


func receive_submission_status(msg: Dictionary) -> void:
	var scope := _submission_scope()
	if scope.is_empty() or msg.get("game_id") != scope.game_id or msg.get("instance_id") != scope.instance_id \
			or msg.get("turn") != turn_number or battle_phase == BattlePhase.Phase.EXECUTING:
		return
	if msg.type == "readiness":
		_ready_groups = msg.ready_groups
		_publish_submission_status()
		return
	if battle_phase != BattlePhase.Phase.SUBMITTING or msg.get("attempt") != _submission_attempt \
			or msg.get("player_id") != scope.player_id or msg.get("group") != multiplayer_my_group:
		return
	if msg.type == "submission_accepted":
		battle_phase = BattlePhase.Phase.WAITING
		_publish_submission_status()
	elif msg.type == "submission_rejected":
		battle_phase = BattlePhase.Phase.PLANNING
		_submission_error = msg.message
		_publish_submission_status()


func _submit_actions_to_server() -> void:
	var actions: Array = []
	for u in get_active_units():
		if u.planned_action == null:
			continue
		actions.append(serialize_order(u, u.planned_action))
	var gs = get_node_or_null("/root/GameServer")
	if gs == null:
		return
	_submission_attempt += 1
	var msg := _submission_scope()
	if msg.is_empty():
		return
	msg.type = "submit_actions"
	msg.actions = actions
	# The host may receive its answer synchronously inside receive_host_packet.
	battle_phase = BattlePhase.Phase.SUBMITTING
	_submission_error = ""
	EventBus.unit_selected_for_planning.emit(null)
	_publish_submission_status()
	if MultiplayerState.is_host:
		if gs.has_method("receive_host_packet"):
			gs.receive_host_packet(msg)
	else:
		gs.server_receive_packet.rpc_id(1, msg)

func start_battle() -> void:
	turn_number = MultiplayerState.pending_battle_state.get("turn", 1) if MultiplayerState.is_multiplayer else 1
	match_had_llm_validated_plan = false
	_llm_previous_response_id = ""
	_drill_llm_group_planned.clear()
	battle_phase = BattlePhase.Phase.PLANNING
	_clear_all_planned_actions()
	replay_terminal = false
	replay_turn_history.clear()
	match_full_turn_history.clear()
	_recent_by_group.clear()
	_kills_by_group.clear()
	EventBus.turn_changed.emit(turn_number)
	EventBus.replay_available_changed.emit(false)
	EventBus.replay_history_changed.emit([], 0)
	_begin_planning(MultiplayerState.pending_battle_state.get("ready_groups", []) if MultiplayerState.is_multiplayer else [])

func get_active_units() -> Array[Unit]:
	var units: Array[Unit] = []
	var filter_by_seat := MultiplayerState.is_multiplayer and not multiplayer_my_group.is_empty()
	for group in groups:
		if filter_by_seat and str(group.name) != multiplayer_my_group:
			continue
		for child in group.get_children():
			if child is Unit and child.is_active:
				units.append(child)
	return units

func get_all_units() -> Array[Unit]:
	var units: Array[Unit] = []
	for group in groups:
		for child in group.get_children():
			if child is Unit:
				units.append(child)
	return units

func _get_unit_stable_id(u: Unit) -> int:
	if not (is_instance_valid(u) and u is Unit):
		return 0
	return int(u.get_meta("unit_id", 0))

func display_unit(unit_id: int) -> Unit:
	if unit_id <= 0:
		return null
	for u in get_all_units():
		if not (is_instance_valid(u) and u is Unit):
			continue
		if _get_unit_stable_id(u) == unit_id:
			return u
	return null

func _clear_all_planned_actions() -> void:
	_llm_option_tables.clear()
	for u in get_active_units():
		u.planned_action = null


func _should_run_llm_batch_for_sp() -> bool:
	if MultiplayerState.is_multiplayer:
		return false
	if ai_group_names.is_empty():
		return false
	var settings := LlmAiSettings.new()
	settings.load_from_disk()
	return settings.has_configured_key()


func _get_planning_units_ordered() -> Array[Unit]:
	var active: Array[Unit] = get_active_units()
	var human_first: Array[Unit] = []
	var ai_list: Array[Unit] = []
	for u in active:
		var gname: String = u.get_parent().name if u.get_parent() else ""
		if gname in ai_group_names:
			ai_list.append(u)
		else:
			human_first.append(u)
	var out: Array[Unit] = []
	out.append_array(human_first)
	out.append_array(ai_list)
	return out


func _apply_llm_choice_map(action_request_by_unit_id: Dictionary, legacy_option_index_by_unit_id: Dictionary = {}) -> Dictionary:
	var any_llm := false
	var partial := false
	for u in get_active_units():
		if not (is_instance_valid(u) and u is Unit and u.is_active):
			continue
		var gname: String = u.get_parent().name if u.get_parent() else ""
		if gname not in ai_group_names:
			continue
		var uid: int = _get_unit_stable_id(u)
		var opts: Array = _llm_option_tables.get(uid, []) as Array
		var idx: int = -1
		if action_request_by_unit_id.has(uid):
			idx = _resolve_option_index_from_action_request(opts, action_request_by_unit_id.get(uid, {}) as Dictionary)
		elif legacy_option_index_by_unit_id.has(uid):
			idx = int(legacy_option_index_by_unit_id[uid])
		else:
			partial = true
			continue
		if idx < 0 or idx >= opts.size():
			partial = true
			continue
		var raw: Variant = opts[idx]
		if typeof(raw) != TYPE_DICTIONARY:
			partial = true
			continue
		var entry: Dictionary = raw
		var ac: ActionInstance = entry.get("ac") as ActionInstance
		if ac == null:
			partial = true
			continue
		_store_planned_action(u, ac, bool(entry.get("is_move", false)))
		any_llm = true
	return { "any_llm": any_llm, "partial": partial }


func _resolve_option_index_from_action_request(opts: Array, request: Dictionary) -> int:
	if request.is_empty():
		return -1
	var req_key: String = str(request.get("action_key", "")).strip_edges()
	var req_cell: Array = request.get("target_cell", []) as Array
	if req_key.is_empty() or req_cell.size() < 2:
		return -1
	var rq: int = int(req_cell[0])
	var rr: int = int(req_cell[1])
	var best_i: int = 1_000_000
	var best_idx: int = -1
	for opt_idx in range(opts.size()):
		var raw: Variant = opts[opt_idx]
		if typeof(raw) != TYPE_DICTIONARY:
			continue
		var entry: Dictionary = raw
		var ac: ActionInstance = entry.get("ac") as ActionInstance
		if ac == null or ac.definition == null:
			continue
		if str(ac.definition.action_key) != req_key:
			continue
		var ex: int = int(ac.end_point.x)
		var ey: int = int(ac.end_point.y)
		if ex != rq or ey != rr:
			continue
		var oi: int = int(entry.get("i", opt_idx))
		if oi < 0:
			continue
		if oi < best_i:
			best_i = oi
			best_idx = oi
	return best_idx


func _debug_print_llm_chosen_actions(by_unit_id: Dictionary) -> void:
	if not OS.is_debug_build():
		return
	for u in get_active_units():
		if not (is_instance_valid(u) and u is Unit and u.is_active):
			continue
		var gname: String = u.get_parent().name if u.get_parent() else ""
		if gname not in ai_group_names:
			continue
		var uid: int = _get_unit_stable_id(u)
		if not by_unit_id.has(uid):
			continue
		var idx: int = int(by_unit_id[uid])
		var uname: String = u.def.name if u.def else "unit"
		var opts: Array = _llm_option_tables.get(uid, []) as Array
		if idx < 0 or idx >= opts.size():
			print("[LLM action] unit_id=%d (%s) option_index=%d — invalid index (fallback will apply)" % [uid, uname, idx])
			continue
		var raw: Variant = opts[idx]
		if typeof(raw) != TYPE_DICTIONARY:
			print("[LLM action] unit_id=%d (%s) option_index=%d — bad option entry" % [uid, uname, idx])
			continue
		var entry: Dictionary = raw
		var ac: ActionInstance = entry.get("ac") as ActionInstance
		var is_move: bool = bool(entry.get("is_move", false))
		if ac == null or ac.definition == null:
			print("[LLM action] unit_id=%d (%s) option_index=%d — missing ActionInstance" % [uid, uname, idx])
			continue
		var ak: String = str(ac.definition.action_key)
		var ex := int(ac.end_point.x)
		var ey := int(ac.end_point.y)
		print(
			"[LLM action] unit_id=%d (%s) option_index=%d %s end=[%d,%d] move=%s"
			% [uid, uname, idx, ak, ex, ey, str(is_move)]
		)


func _log_llm_failure_result(http_result: Dictionary) -> void:
	var err: String = str(http_result.get("error", "?"))
	var detail: String = str(http_result.get("detail", "")).strip_edges()
	print("[LLM] request failed: error=%s" % err)
	if not detail.is_empty():
		print("[LLM] detail: %s" % detail)
	if http_result.has("http_status"):
		print("[LLM] http_status: %s" % str(http_result.get("http_status")))
	if http_result.has("result_code"):
		print("[LLM] result_code: %s" % str(http_result.get("result_code")))
	var snip: String = str(http_result.get("body_snippet", "")).strip_edges()
	if not snip.is_empty():
		print("[LLM] body_snippet: %s" % snip)


func _log_llm_usage(tag: String, http_result: Dictionary) -> void:
	var usage: Dictionary = http_result.get("usage", {}) as Dictionary
	if usage.is_empty():
		return
	var parts: Array[String] = []
	for k in usage.keys():
		parts.append("%s=%s" % [str(k), str(usage[k])])
	print("[%s] usage: %s" % [tag, ", ".join(parts)])


func _planning_api_call(
	client: LlmOpenAiClient,
	http: HTTPRequest,
	settings: LlmAiSettings,
	system_prompt: String,
	user_json: String,
	previous_response_id: String = "",
) -> Dictionary:
	if settings.use_responses_api:
		return await client.responses_create(
			http,
			settings.get_effective_base_url(),
			settings.api_key,
			settings.model,
			system_prompt,
			user_json,
			settings.reasoning_effort,
			settings.planning_max_tokens,
			previous_response_id,
		)
	var messages: Array = [
		{"role": "system", "content": system_prompt},
		{"role": "user", "content": user_json},
	]
	return await client.chat_completions(
		http,
		settings.get_effective_base_url(),
		settings.api_key,
		settings.model,
		messages,
		LlmOpenAiClient.Profile.PLANNING,
		settings.planning_max_tokens,
	)


func _parse_prediction_hypotheses(raw: String) -> Dictionary:
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		return {}
	var obj: Dictionary = parsed
	var arr: Array = obj.get("enemy_predictions", []) as Array
	if arr.is_empty():
		return {}
	return {"enemy_predictions": arr}


func _llm_batch_run_async(schedule_gen: int) -> void:
	if schedule_gen != _llm_batch_generation:
		return
	_llm_batch_running = true
	EventBus.llm_planning_status.emit("requesting", "Calling model…")
	var settings := LlmAiSettings.new()
	settings.load_from_disk()
	if not settings.has_configured_key():
		_llm_batch_running = false
		EventBus.llm_planning_status.emit("idle", "")
		return
	var snapshot: Dictionary = LlmPlanningSnapshot.build_for_llm(self)
	LlmPlanningPayloadLog.write_turn_if_enabled(turn_number, snapshot, settings)
	var http_result: Dictionary
	var retry_system_prompt: String = ""
	var retry_user_json: String = ""
	EventBus.llm_planning_status.emit("waiting", "Waiting for API…")
	var system_prompt: String = LlmPlanningPrompts.system_prompt_for_version(settings.planning_prompt_version)
	var use_two_call_effective: bool = settings.use_two_call_planning and LlmPlanningPrompts.supports_two_call(settings.planning_prompt_version)
	if use_two_call_effective:
		var pred_payload: Dictionary = snapshot.duplicate(true)
		LlmPlanningSnapshot.prepare_snapshot_for_prediction_api_call(pred_payload)
		var user_json := JSON.stringify(pred_payload)
		if user_json.is_empty():
			_llm_batch_running = false
			EventBus.llm_planning_status.emit("failed", "Snapshot encode failed.")
			return
		var prediction_prompt: String = LlmPlanningPrompts.prediction_only_prompt_for_version(settings.planning_prompt_version)
		var pred_result: Dictionary = await _planning_api_call(
			_llm_openai,
			_llm_http,
			settings,
			prediction_prompt,
			user_json,
			_llm_previous_response_id,
		)
		_log_llm_usage("LLM prediction", pred_result)
		var pred_raw: String = str(pred_result.get("content", ""))
		var pred_thinking: String = str(pred_result.get("thinking", ""))
		var pred_usage: Dictionary = pred_result.get("usage", {}) as Dictionary
		var pred_hyp: Dictionary = {}
		if pred_result.get("ok", false):
			pred_hyp = _parse_prediction_hypotheses(pred_raw)
		LlmPlanningPayloadLog.write_prediction_if_enabled(
			turn_number, "ai", pred_raw, pred_hyp, pred_thinking, pred_usage, settings
		)
		if OS.is_debug_build():
			if not pred_thinking.strip_edges().is_empty():
				print("[LLM prediction thinking] ", pred_thinking)
			if not pred_raw.strip_edges().is_empty():
				print("[LLM prediction content] ", pred_raw)
		var second_snapshot: Dictionary = snapshot.duplicate(true)
		if not pred_hyp.is_empty():
			second_snapshot["enemy_prediction_hypotheses"] = pred_hyp
			LlmPlanningSnapshot.apply_prediction_hypotheses_to_legal_options(second_snapshot, pred_hyp)
		var second_json: String = JSON.stringify(second_snapshot)
		retry_system_prompt = LlmPlanningPrompts.action_only_system_prompt_for_version(settings.planning_prompt_version)
		retry_user_json = second_json
		http_result = await _planning_api_call(
			_llm_openai,
			_llm_http,
			settings,
			retry_system_prompt,
			second_json,
			_llm_previous_response_id,
		)
	else:
		var user_json := JSON.stringify(snapshot)
		if user_json.is_empty():
			_llm_batch_running = false
			EventBus.llm_planning_status.emit("failed", "Snapshot encode failed.")
			return
		retry_system_prompt = system_prompt
		retry_user_json = user_json
		http_result = await _planning_api_call(
			_llm_openai,
			_llm_http,
			settings,
			system_prompt,
			user_json,
			_llm_previous_response_id,
		)
	_log_llm_usage("LLM planning", http_result)
	_llm_batch_running = false
	if schedule_gen != _llm_batch_generation:
		return
	if not http_result.get("ok", false):
		_log_llm_failure_result(http_result)
		if str(http_result.get("error", "")) != "cancelled":
			_llm_previous_response_id = ""
		EventBus.llm_planning_status.emit("failed", "LLM error: %s" % str(http_result.get("error", "?")))
		return
	var parse: Dictionary = {}
	var apply: Dictionary = {}
	var retries_used: int = 0
	while true:
		EventBus.llm_planning_status.emit("parsing", "Validating…")
		parse = LlmPlanningResponseParser.parse_json_actions(str(http_result.get("content", "")))
		if parse.get("ok", false):
			var action_req_by_id: Dictionary = parse.get("action_request_by_unit_id", {}) as Dictionary
			var legacy_by_id: Dictionary = parse.get("legacy_option_index_by_unit_id", {}) as Dictionary
			if OS.is_debug_build():
				_debug_print_llm_chosen_actions(legacy_by_id)
			apply = _apply_llm_choice_map(action_req_by_id, legacy_by_id)
			if not bool(apply.get("partial", false)):
				break
		if retries_used >= 1:
			if not parse.get("ok", false):
				print("[LLM] parse_json_actions: %s" % str(parse))
				_llm_previous_response_id = ""
				EventBus.llm_planning_status.emit("failed", "Bad JSON: %s" % str(parse.get("error", "?")))
			else:
				EventBus.llm_planning_status.emit("failed", "LLM returned invalid plans after retry.")
			return
		retries_used += 1
		EventBus.llm_planning_status.emit("retrying", "Retrying invalid actions…")
		http_result = await _planning_api_call(
			_llm_openai,
			_llm_http,
			settings,
			retry_system_prompt,
			retry_user_json,
			_llm_previous_response_id,
		)
		_log_llm_usage("LLM planning retry", http_result)
		if not http_result.get("ok", false):
			_log_llm_failure_result(http_result)
			if str(http_result.get("error", "")) != "cancelled":
				_llm_previous_response_id = ""
			EventBus.llm_planning_status.emit("failed", "LLM error: %s" % str(http_result.get("error", "?")))
			return
	if settings.use_responses_api:
		var rid: String = str(http_result.get("response_id", "")).strip_edges()
		_llm_previous_response_id = rid if not rid.is_empty() else ""
	var _thinking: String = str(http_result.get("thinking", "")).strip_edges()
	var _op: String = str(parse.get("opponent_prediction", "")).strip_edges()
	var _rs: String = str(parse.get("reasoning_summary", "")).strip_edges()
	if OS.is_debug_build():
		if not _thinking.is_empty():
			print("[LLM thinking] ", _thinking)
		if not _op.is_empty():
			print("[LLM opponent prediction] ", _op)
		if not _rs.is_empty():
			print("[LLM reasoning] ", _rs)
	if not _thinking.is_empty() or not _op.is_empty() or not _rs.is_empty():
		EventBus.llm_thinking_updated.emit("ai", _thinking, _op, _rs)
	if bool(apply.get("any_llm", false)):
		match_had_llm_validated_plan = true
	if bool(apply.get("partial", false)):
		EventBus.llm_planning_status.emit("failed", "LLM returned incomplete plans — some units missing.")
	else:
		EventBus.llm_planning_status.emit("ready", "Opponent plan ready.")
	_llm_after_batch_apply()


func _llm_after_batch_apply() -> void:
	if _all_units_have_planned_action():
		EventBus.planning_complete.emit()
	elif current_unit == null and not _drill_llm_running:
		_select_planning_unit()

func _on_llm_retry_requested() -> void:
	if battle_phase != BattlePhase.Phase.PLANNING:
		return
	if _llm_batch_running or _drill_llm_running:
		return
	if not _should_run_llm_batch_for_sp():
		return
	for u in get_active_units():
		if not (is_instance_valid(u) and u is Unit and u.is_active):
			continue
		var gname: String = u.get_parent().name if u.get_parent() else ""
		if gname in ai_group_names or drill_scripted_groups.get(gname, "") == "llm_ai":
			u.planned_action = null
	_drill_llm_group_planned.clear()
	_llm_batch_generation += 1
	var schedule_gen: int = _llm_batch_generation
	EventBus.llm_planning_status.emit("idle", "")
	call_deferred("_llm_batch_run_async", schedule_gen)

func _unhandled_input(event: InputEvent) -> void:
	if battle_phase != BattlePhase.Phase.PLANNING:
		return

	if event is InputEventMouseMotion:
		var cell = Navigation.world_to_cell(get_global_mouse_position())
		var match_ac = null
		for entry in current_acs:
			if HexGrid.cell_equal(cell, entry.ac.end_point):
				match_ac = entry.ac
				break
		var from_cell := current_unit.cell if current_unit else Vector2.ZERO
		EventBus.show_move_path.emit(match_ac, from_cell)

	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var cell = Navigation.world_to_cell(get_global_mouse_position())
		for entry in current_acs:
			if HexGrid.cell_equal(cell, entry.ac.end_point):
				_store_planned_action(current_unit, entry.ac, entry.is_move)
				_advance_planning()
				return
		var units_at_cell = _get_units_at_cell_for_planning(cell)
		if offline_match != null:
			units_at_cell = units_at_cell.filter(func(unit: Unit): return unit.visible)
		var friendly_at_cell: Array = []
		for u in units_at_cell:
			var gname: String = u.get_parent().name if u.get_parent() else ""
			if gname not in ai_group_names:
				friendly_at_cell.append(u)
		# Switch units even when Move/Ability is armed (otherwise stuck after last human plans while LLM loads).
		if friendly_at_cell.size() > 1:
			EventBus.show_units_panel.emit(friendly_at_cell)
			return
		if friendly_at_cell.size() == 1:
			var picked: Unit = friendly_at_cell[0]
			if current_unit == null or picked != current_unit or not selected_action_key.is_empty():
				EventBus.show_units_panel.emit([])
				_select_unit_for_planning(picked)
				return
		# No action selected: allow clicking a unit to select it for planning
		if selected_action_key.is_empty():
			if units_at_cell.size() > 1:
				EventBus.show_units_panel.emit(units_at_cell)
			elif units_at_cell.size() == 1:
				EventBus.show_units_panel.emit([])  # Hide unit selector when picking single unit
				_select_unit_for_planning(units_at_cell[0])
				return
			else:
				EventBus.show_units_panel.emit([])  # Hide unit selector when clicking off (empty tile)

	if event is InputEventKey and event.pressed:
		if event.keycode == KEY_ENTER or event.keycode == KEY_KP_ENTER:
			var can_execute: bool = _all_units_have_planned_action()
			if can_execute:
				_execute_planned_actions()
		elif event.keycode == KEY_TAB:
			_cycle_planning_unit(1 if not event.shift_pressed else -1)

func _store_planned_action(unit: Unit, ac: ActionInstance, is_move: bool) -> void:
	unit.planned_action = ac
	unit.planned_action_is_move = is_move

func _all_units_have_planned_action() -> bool:
	var active = get_active_units()
	if active.is_empty():
		return false
	for u in active:
		if u.planned_action == null:
			return false
	return true

func _begin_planning(ready_groups: Array = []) -> void:
	battle_phase = BattlePhase.Phase.PLANNING
	_llm_openai.cancel_inflight(_llm_http)
	_drill_llm_openai.cancel_inflight(_drill_llm_http)
	_drill_llm_running = false
	_llm_batch_generation += 1
	var schedule_gen: int = _llm_batch_generation
	_drill_llm_group_planned.clear()
	_clear_all_planned_actions()
	planning_unit_index = 0
	EventBus.planning_started.emit()
	EventBus.llm_planning_status.emit("idle", "")
	_submission_error = ""
	_ready_groups = ready_groups
	if MultiplayerState.is_multiplayer and not ready_groups.is_empty():
		if multiplayer_my_group in ready_groups:
			battle_phase = BattlePhase.Phase.WAITING
		_publish_submission_status()
		if battle_phase == BattlePhase.Phase.WAITING:
			return
	if _should_run_llm_batch_for_sp():
		call_deferred("_llm_batch_run_async", schedule_gen)
	_select_planning_unit()

## Returns all active units at cell (player + opponent) for planning/selection.
func _get_units_at_cell_for_planning(cell: Vector2) -> Array:
	var result: Array = []
	for u in get_active_units():
		if HexGrid.cell_equal(u.cell, cell):
			result.append(u)
	return result

func _select_unit_for_planning(unit: Unit) -> void:
	var active = _get_planning_units_ordered()
	var idx = active.find(unit)
	if idx >= 0:
		planning_unit_index = idx
		_select_planning_unit()
		if _all_units_have_planned_action():
			EventBus.planning_complete.emit()

func _cycle_planning_unit(delta: int) -> void:
	var active = _get_planning_units_ordered()
	if active.is_empty():
		return
	planning_unit_index = wrapi(planning_unit_index + delta, 0, active.size())
	_select_planning_unit()
	if _all_units_have_planned_action():
		EventBus.planning_complete.emit()

func _advance_planning() -> void:
	var active = _get_planning_units_ordered()
	if active.is_empty():
		return
	# Find next unit without a planned action (wrap from current index)
	var start_idx := planning_unit_index + 1
	for i in active.size():
		var idx := (start_idx + i) % active.size()
		if active[idx].planned_action == null:
			planning_unit_index = idx
			_select_planning_unit()
			return
		# Local play completes once, after checking every human unit.
		if offline_match != null and i + 1 < active.size():
			continue
		# All units have planned actions - clear highlights before completing
		current_unit = null
		current_acs = []
		selected_action_key = ""
		EventBus.unit_selected_for_planning.emit(null)
		_update_highlights()
		EventBus.planning_complete.emit()

func _select_planning_unit() -> void:
	var active = _get_planning_units_ordered()
	if active.is_empty():
		current_unit = null
		current_acs = []
		selected_action_key = ""
		_update_highlights()
		EventBus.unit_selected_for_planning.emit(null)
		return
	var next_unit: Unit = active[planning_unit_index]
	var unit_group_name: String = next_unit.get_parent().name if next_unit.get_parent() else ""
	# Drill-scripted groups: auto-plan via deterministic script or secondary LLM.
	if drill_scripted_groups.has(unit_group_name):
		var script_name: String = str(drill_scripted_groups[unit_group_name])
		if script_name == "llm_ai":
			current_unit = null
			selected_action_key = ""
			EventBus.unit_selected_for_planning.emit(null)
			_run_drill_llm_planning_for(next_unit, unit_group_name)
			return
		var choice: Dictionary = DrillScriptAI.pick_action(next_unit, groups, script_name)
		if not choice.is_empty():
			_store_planned_action(next_unit, choice.ac, choice.is_move)
		_advance_planning()
		return
	# Do not assign current_unit to AI: keeps action selector, highlights, and click-to-commit on the player.
	if unit_group_name in ai_group_names:
		# Clear last human's move/ability selection so map clicks can switch units while LLM runs (see _unhandled_input).
		current_unit = null
		selected_action_key = ""
		EventBus.unit_selected_for_planning.emit(null)
		EventBus.action_key_selected.emit("")
		_run_ai_planning_for(next_unit)
		return
	current_unit = next_unit
	selected_action_key = ""
	EventBus.unit_selected_for_planning.emit(current_unit)
	_build_combined_acs()

func _run_ai_planning_for(unit: Unit) -> void:
	if _should_run_llm_batch_for_sp():
		if _llm_batch_running:
			EventBus.llm_planning_status.emit("waiting", "Waiting for opponent model…")
			while _llm_batch_running:
				await get_tree().process_frame
		if is_instance_valid(unit) and unit.planned_action != null:
			_advance_planning()
		return
	if not is_instance_valid(unit):
		return
	_advance_planning()


## Drill LLM-vs-LLM: plans an entire drill-scripted group via a secondary LLM call.
func _run_drill_llm_planning_for(unit: Unit, group_name: String) -> void:
	var gen_at_start: int = _llm_batch_generation
	if not _drill_llm_group_planned.get(group_name, false):
		if _drill_llm_running:
			EventBus.llm_planning_status.emit("waiting", "Waiting for drill LLM…")
			while _drill_llm_running:
				await get_tree().process_frame
			if gen_at_start != _llm_batch_generation:
				return
		if not _drill_llm_group_planned.get(group_name, false):
			_drill_llm_running = true
			await _drill_llm_batch_for_group(group_name)
			if gen_at_start != _llm_batch_generation:
				return
			_drill_llm_running = false
			_drill_llm_group_planned[group_name] = true
	if gen_at_start != _llm_batch_generation:
		return
	if is_instance_valid(unit) and unit.planned_action != null:
		_advance_planning()
		return
	# Fallback: if the LLM didn't produce an action, use the classic heuristic AI.
	if is_instance_valid(unit):
		var fallback: Dictionary = DrillScriptAI.pick_action(unit, groups, "advance_straight")
		if not fallback.is_empty():
			_store_planned_action(unit, fallback.ac, fallback.is_move)
	_advance_planning()


## Runs a standalone LLM batch for a drill-scripted group by temporarily swapping ai_group_names.
func _drill_llm_batch_for_group(group_name: String) -> void:
	EventBus.llm_planning_status.emit("requesting", "Calling model for %s…" % group_name)
	var settings := LlmAiSettings.new()
	settings.load_from_disk()
	if not settings.has_configured_key():
		EventBus.llm_planning_status.emit("idle", "")
		return

	# Temporarily treat only this group as AI so the snapshot is built from its perspective.
	var saved_ai := ai_group_names.duplicate()
	ai_group_names.clear()
	ai_group_names.append(group_name)
	var snapshot: Dictionary = LlmPlanningSnapshot.build_for_llm(self)
	var drill_options: Dictionary = _llm_option_tables.duplicate(true)
	ai_group_names = saved_ai
	LlmPlanningPayloadLog.write_turn_if_enabled(turn_number, snapshot, settings)

	var system_prompt: String = LlmPlanningPrompts.system_prompt_for_version(settings.planning_prompt_version)
	EventBus.llm_planning_status.emit("waiting", "Waiting for %s API…" % group_name)
	var http_result: Dictionary
	var retry_system_prompt: String = ""
	var retry_user_json: String = ""
	var use_two_call_effective: bool = settings.use_two_call_planning and LlmPlanningPrompts.supports_two_call(settings.planning_prompt_version)
	if use_two_call_effective:
		var pred_payload: Dictionary = snapshot.duplicate(true)
		LlmPlanningSnapshot.prepare_snapshot_for_prediction_api_call(pred_payload)
		var user_json := JSON.stringify(pred_payload)
		if user_json.is_empty():
			EventBus.llm_planning_status.emit("failed", "Snapshot encode failed for %s." % group_name)
			return
		var prediction_prompt: String = LlmPlanningPrompts.prediction_only_prompt_for_version(settings.planning_prompt_version)
		var pred_result: Dictionary = await _planning_api_call(
			_drill_llm_openai,
			_drill_llm_http,
			settings,
			prediction_prompt,
			user_json,
		)
		_log_llm_usage("DrillLLM prediction %s" % group_name, pred_result)
		var pred_raw: String = str(pred_result.get("content", ""))
		var pred_thinking: String = str(pred_result.get("thinking", ""))
		var pred_usage: Dictionary = pred_result.get("usage", {}) as Dictionary
		var pred_hyp: Dictionary = {}
		if pred_result.get("ok", false):
			pred_hyp = _parse_prediction_hypotheses(pred_raw)
		LlmPlanningPayloadLog.write_prediction_if_enabled(
			turn_number, "drill_" + group_name, pred_raw, pred_hyp, pred_thinking, pred_usage, settings
		)
		if OS.is_debug_build():
			if not pred_thinking.strip_edges().is_empty():
				print("[DrillLLM %s prediction thinking] %s" % [group_name, pred_thinking])
			if not pred_raw.strip_edges().is_empty():
				print("[DrillLLM %s prediction content] %s" % [group_name, pred_raw])
		var second_snapshot: Dictionary = snapshot.duplicate(true)
		if not pred_hyp.is_empty():
			second_snapshot["enemy_prediction_hypotheses"] = pred_hyp
			LlmPlanningSnapshot.apply_prediction_hypotheses_to_legal_options(second_snapshot, pred_hyp)
		var second_json: String = JSON.stringify(second_snapshot)
		retry_system_prompt = LlmPlanningPrompts.action_only_system_prompt_for_version(settings.planning_prompt_version)
		retry_user_json = second_json
		http_result = await _planning_api_call(
			_drill_llm_openai,
			_drill_llm_http,
			settings,
			retry_system_prompt,
			second_json,
		)
	else:
		var user_json := JSON.stringify(snapshot)
		if user_json.is_empty():
			EventBus.llm_planning_status.emit("failed", "Snapshot encode failed for %s." % group_name)
			return
		retry_system_prompt = system_prompt
		retry_user_json = user_json
		http_result = await _planning_api_call(
			_drill_llm_openai,
			_drill_llm_http,
			settings,
			system_prompt,
			user_json,
		)
	_log_llm_usage("DrillLLM planning %s" % group_name, http_result)
	if not http_result.get("ok", false):
		var err_msg := str(http_result.get("error", "?"))
		print("[DrillLLM] %s batch failed: %s" % [group_name, err_msg])
		EventBus.llm_planning_status.emit("failed", "Drill LLM error: %s" % err_msg)
		return

	var parse: Dictionary = {}
	var apply: Dictionary = {}
	var retries_used: int = 0
	while true:
		EventBus.llm_planning_status.emit("parsing", "Validating %s…" % group_name)
		parse = LlmPlanningResponseParser.parse_json_actions(str(http_result.get("content", "")))
		if parse.get("ok", false):
			# Apply choices: swap option tables + ai_group_names so _apply_llm_choice_map targets this group.
			var action_req_by_id: Dictionary = parse.get("action_request_by_unit_id", {}) as Dictionary
			var legacy_by_id: Dictionary = parse.get("legacy_option_index_by_unit_id", {}) as Dictionary
			var primary_options := _llm_option_tables.duplicate(true)
			_llm_option_tables = drill_options
			var saved_ai2 := ai_group_names.duplicate()
			ai_group_names.clear()
			ai_group_names.append(group_name)
			if OS.is_debug_build():
				_debug_print_llm_chosen_actions(legacy_by_id)
			apply = _apply_llm_choice_map(action_req_by_id, legacy_by_id)
			ai_group_names = saved_ai2
			_llm_option_tables = primary_options
			if not bool(apply.get("partial", false)):
				break
		if retries_used >= 1:
			if not parse.get("ok", false):
				print("[DrillLLM] %s parse failed: %s" % [group_name, str(parse)])
				EventBus.llm_planning_status.emit("failed", "Bad JSON from drill LLM.")
			else:
				EventBus.llm_planning_status.emit("failed", "Drill LLM returned invalid plans for %s." % group_name)
			return
		retries_used += 1
		EventBus.llm_planning_status.emit("retrying", "Retrying %s invalid actions…" % group_name)
		http_result = await _planning_api_call(
			_drill_llm_openai,
			_drill_llm_http,
			settings,
			retry_system_prompt,
			retry_user_json,
		)
		_log_llm_usage("DrillLLM planning retry %s" % group_name, http_result)
		if not http_result.get("ok", false):
			var retry_err := str(http_result.get("error", "?"))
			print("[DrillLLM] %s retry failed: %s" % [group_name, retry_err])
			EventBus.llm_planning_status.emit("failed", "Drill LLM error: %s" % retry_err)
			return

	var _drill_thinking: String = str(http_result.get("thinking", "")).strip_edges()
	var _drill_op: String = str(parse.get("opponent_prediction", "")).strip_edges()
	var _drill_rs: String = str(parse.get("reasoning_summary", "")).strip_edges()
	if OS.is_debug_build():
		if not _drill_thinking.is_empty():
			print("[DrillLLM %s thinking] %s" % [group_name, _drill_thinking])
		if not _drill_op.is_empty():
			print("[DrillLLM %s opponent prediction] %s" % [group_name, _drill_op])
		if not _drill_rs.is_empty():
			print("[DrillLLM %s reasoning] %s" % [group_name, _drill_rs])
	if not _drill_thinking.is_empty() or not _drill_op.is_empty() or not _drill_rs.is_empty():
		EventBus.llm_thinking_updated.emit("drill:" + group_name, _drill_thinking, _drill_op, _drill_rs)

	if bool(apply.get("any_llm", false)):
		match_had_llm_validated_plan = true

	if bool(apply.get("partial", false)):
		EventBus.llm_planning_status.emit("failed", "Drill LLM returned incomplete plans for %s." % group_name)
	else:
		EventBus.llm_planning_status.emit("ready", "%s plan ready." % group_name.capitalize())


func _build_combined_acs() -> void:
	current_acs = []
	if current_unit == null:
		_update_highlights()
		return
	# Only show options when an action is selected
	if not selected_action_key.is_empty():
		var options = current_unit.abilities_db.get_options_for_action_key(selected_action_key)
		current_acs.assign(options)
	_update_highlights()

func _update_highlights() -> void:
	EventBus.show_move_path.emit(null, Vector2.ZERO)
	if current_unit != null:
		EventBus.show_selected_unit_cell.emit(current_unit.cell)
	else:
		EventBus.show_selected_unit_cell.emit(null)
	if current_acs.is_empty():
		EventBus.show_move_acs.emit([])
		EventBus.show_attack_acs.emit([], Vector2.ZERO)
		return
	var move_acs: Array = []
	var attack_acs: Array = []
	for entry in current_acs:
		if entry.is_move:
			move_acs.append(entry.ac)
		else:
			attack_acs.append(entry.ac)
	EventBus.show_move_acs.emit(move_acs)
	EventBus.show_attack_acs.emit(attack_acs, current_unit.cell)

func _build_player_actions_from_units() -> Dictionary:
	var player_actions: Dictionary = {}
	for group in groups:
		if not group is Node2D:
			continue
		var gname: String = group.name
		player_actions[gname] = []
		for child in group.get_children():
			if not child is Unit or not child.is_active:
				continue
			var u: Unit = child
			if u.planned_action != null:
				player_actions[gname].append(serialize_order(u, u.planned_action))
	return player_actions


func serialize_order(u: Unit, ac: ActionInstance) -> Dictionary:
	var action_key: String = ac.definition.action_key if ac.definition else ""
	var path_arr: Array = []
	for p in ac.path:
		path_arr.append([int(p.x), int(p.y)])
	var end_arr: Array = [int(ac.end_point.x), int(ac.end_point.y)]
	var atype: String = Actions.get_action_type(action_key) if action_key else ""
	if atype in ["fast move", "move", "slow move"]:
		path_arr.append(end_arr)
	return {
		"unit_id": _get_unit_stable_id(u),
		"action_key": action_key,
		"path": path_arr,
		"end_point": end_arr
	}


func _execute_planned_actions() -> void:
	if offline_match != null and not offline_match.commit():
		return
	print("[EXEC] _execute_planned_actions START")
	battle_phase = BattlePhase.Phase.EXECUTING
	EventBus.unit_selected_for_planning.emit(null)
	EventBus.show_selected_unit_cell.emit(null)
	EventBus.show_move_path.emit(null, Vector2.ZERO)
	EventBus.show_move_acs.emit([])
	var orders := _build_player_actions_from_units()
	var diagnostics: Dictionary = offline_match.diagnostics() if offline_match else {}
	var result := match_session.submit(orders, diagnostics)
	if result == null:
		push_error(match_session.error)
		var ui := get_parent().get_node_or_null("turn_ui")
		if ui:
			ui.show_offline_result({"winner": "", "termination_reason": "resolution_failed"})
		return
	var view := PlayerTurnView.prepare(result, _resolve_replay_observer_group_name())
	_record_analysis(result)
	turn_committed.emit(result)
	_clear_all_planned_actions()
	if not await playback.play(self, view):
		return
	replay_terminal = match_session.closed
	store_replay_view(view)
	if offline_match != null:
		offline_match.present(result)
	turn_presented.emit()
	# Local planners still bind orders to all living actors, including those
	# behind fog. No opponent actors are needed after a terminal verdict.
	if not match_session.closed:
		for group in match_session.state().groups:
			get_node(group.name).set_meta("resource_inventory", group.get("resources", {}))
			for spec in group.units:
				if display_unit(spec.unit_id) == null:
					add_display_unit(group.name, spec).hide()
		turn_number = match_session.turn_number()
		EventBus.turn_changed.emit(turn_number)
		_begin_planning()


func _record_analysis(result: TurnResult) -> void:
	# Exact submissions, capture and diagnostics remain in MatchSession.
	var recording := {"actions": [], "summary": [], "died_ids": [], "hits": []}
	var sides := {}
	for group in result.starting_state.groups:
		for unit in group.units:
			sides[unit.unit_id] = group.name
	for phase in result.phases:
		for action in phase.actions:
			var entry: Dictionary = action.duplicate(true)
			entry.unit_id = entry.actor_id
			entry.erase("actor_id")
			entry.group_name = sides.get(entry.unit_id, "")
			entry.type = phase.name
			recording.actions.append(entry)
		for order in phase.cancellations:
			recording.summary.append({"group_name": sides.get(order.actor_id, ""),
				"unit_id": order.actor_id, "action_key": order.action_key,
				"cancelled": true, "reason": order.reason, "action_type": phase.name})
		for hit in phase.hits:
			var event: Dictionary = hit.duplicate(true)
			event.phase = phase.name
			recording.hits.append(event)
		for uid in phase.unit_changes:
			if phase.unit_changes[uid].removed:
				recording.died_ids.append(uid)
	match_full_turn_history.append({"turn": result.resolved_turn, "recording": recording})

	for group in result.starting_state.groups:
		var observer: String = group.name
		if observer not in ai_group_names and drill_scripted_groups.get(observer) != "llm_ai":
			continue
		var view := PlayerTurnView.prepare(result, observer)
		var recent: Array = _recent_by_group.get_or_add(observer, [])
		recent.append(LlmPlanningRecentTurns.from_view(view))
		if recent.size() > LlmPlanningRecentTurns.MAX_TURNS:
			recent.pop_front()
		for phase in view.phases:
			for change in phase.unit_changes.values():
				if change.removed and not change.disappeared and change.group != observer:
					_kills_by_group[observer] = _kills_by_group.get(observer, 0) + 1


func planning_observations(observer: String) -> Array:
	return _recent_by_group.get(observer, []).duplicate(true)


func confirmed_kills(observer: String) -> int:
	return _kills_by_group.get(observer, 0)


func _get_replay_turn_numbers() -> Array:
	var turn_numbers: Array = []
	for entry in replay_turn_history:
		if not (entry is Dictionary):
			continue
		turn_numbers.append(int(entry.get("turn", 0)))
	return turn_numbers

func _get_replay_history_entry(requested_turn: int) -> Dictionary:
	if replay_turn_history.is_empty():
		return {}
	if requested_turn <= 0:
		return replay_turn_history[replay_turn_history.size() - 1]
	for idx in range(replay_turn_history.size() - 1, -1, -1):
		var entry: Dictionary = replay_turn_history[idx]
		if int(entry.get("turn", -1)) == requested_turn:
			return entry
	return replay_turn_history[replay_turn_history.size() - 1]

func _emit_replay_history_changed(selected_turn: int = 0) -> void:
	var turn_numbers: Array = _get_replay_turn_numbers()
	if selected_turn <= 0 and not turn_numbers.is_empty():
		selected_turn = int(turn_numbers[turn_numbers.size() - 1])
	EventBus.replay_history_changed.emit(turn_numbers, selected_turn)

func _on_unit_pick_requested(unit: Unit) -> void:
	if battle_phase != BattlePhase.Phase.PLANNING:
		return
	_select_unit_for_planning(unit)

func store_replay_view(view: Dictionary) -> void:
	if view.is_empty() or view.observer_group != _resolve_replay_observer_group_name():
		return
	replay_turn_history.append({"turn": view.resolved_turn, "view": view.duplicate(true)})
	if replay_turn_history.size() > MAX_REPLAY_TURN_HISTORY:
		replay_turn_history.pop_front()
	EventBus.replay_available_changed.emit(true)
	_emit_replay_history_changed(view.resolved_turn)


func can_replay_turn() -> bool:
	return not replaying and not playback.is_playing() and not _llm_batch_running and not _drill_llm_running \
		and (battle_phase == BattlePhase.Phase.PLANNING or replay_terminal)


func _on_replay_turn_requested(requested_turn: int) -> void:
	if not can_replay_turn():
		return
	var entry := _get_replay_history_entry(requested_turn)
	if not entry.has("view"):
		return
	var return_phase := battle_phase
	replaying = true
	battle_phase = BattlePhase.Phase.EXECUTING
	_emit_replay_history_changed(entry.turn)
	EventBus.replay_started.emit()
	EventBus.show_selected_unit_cell.emit(null)
	EventBus.show_move_path.emit(null, Vector2.ZERO)
	EventBus.show_move_acs.emit([])
	EventBus.show_attack_acs.emit([], Vector2.ZERO)

	# Keep the draft actors and their ActionInstance references intact, even
	# when the historical roster lacks some of today's units.
	var parked := Node2D.new()
	parked.hide()
	add_child(parked)
	var original := groups
	groups = []
	for group in original:
		group.reparent(parked)
		var temporary := Node2D.new()
		temporary.name = group.name
		add_child(temporary)
		groups.append(temporary)
	var hex_map := get_parent().get_node_or_null("hex_map")
	var tiles: Dictionary = hex_map.get_tile_resource_state() if hex_map and hex_map.has_method("get_tile_resource_state") else {}
	await playback.play(self, entry.view.duplicate(true))
	for group in groups:
		group.free()
	groups = original
	for group in groups:
		group.reparent(self)
	parked.free()
	var visibility := {}
	for unit in get_all_units():
		visibility[unit] = unit.visible
	if hex_map and hex_map.has_method("apply_tile_resource_state"):
		hex_map.apply_tile_resource_state(tiles)
	if hex_map and hex_map.has_method("refresh_fog"):
		hex_map.refresh_fog()
	for unit in visibility:
		unit.visible = visibility[unit]
	if battle_phase != BattlePhase.Phase.SUSPENDED:
		battle_phase = return_phase
	if battle_phase == BattlePhase.Phase.PLANNING:
		_update_highlights()
	replaying = false
	EventBus.replay_finished.emit()


func _resolve_replay_observer_group_name() -> String:
	if not multiplayer_my_group.is_empty():
		return multiplayer_my_group
	if groups.is_empty():
		return ""
	return str(groups[0].name)

## Play only the authorized view. Legacy packets have no confirmed combat events.
func play_resolved_turn(turn_result: Dictionary, final_state: Dictionary) -> void:
	if playback.is_playing() or replaying:
		return
	var observer := _resolve_replay_observer_group_name()
	var view := PlayerTurnView.from_dict(turn_result)
	if not turn_result.has("version") and turn_result.has("actions"):
		view = preload("res://src/battle/legacy_turn_view.gd").prepare(
			turn_result, _last_server_state, final_state, observer, turn_number
		)
	if view.is_empty():
		if not final_state.is_empty():
			if MultiplayerState.is_multiplayer:
				MultiplayerState.pending_battle_state = final_state
			apply_server_state(final_state)
		return
	if view.observer_group != observer or view.resolved_turn != turn_number \
			or view.match_id != final_state.get("game_id", "legacy") or view.instance_id != final_state.get("instance_id", "legacy"):
		return
	battle_phase = BattlePhase.Phase.EXECUTING
	EventBus.unit_selected_for_planning.emit(null)
	EventBus.show_selected_unit_cell.emit(null)
	EventBus.show_move_path.emit(null, Vector2.ZERO)
	EventBus.show_move_acs.emit([])
	EventBus.show_attack_acs.emit([], Vector2.ZERO)
	_clear_all_planned_actions()
	if not await playback.play(self, view):
		return
	store_replay_view(view)
	_last_server_state = view.final_state
	if MultiplayerState.is_multiplayer:
		MultiplayerState.pending_battle_state = final_state
	turn_number = int(view.final_state.get("turn", turn_number + 1))
	turn_presented.emit()
	if view.outcome.get("status", "playing") == "playing":
		EventBus.turn_changed.emit(turn_number)
		_begin_planning(final_state.get("ready_groups", []))
	else:
		show_multiplayer_verdict(view.outcome)
