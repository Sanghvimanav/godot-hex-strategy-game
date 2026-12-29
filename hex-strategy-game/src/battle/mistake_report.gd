extends RefCounted
## Single-player diagnostics have a separate format and directory. Never
## export Arena traces, training pairs, or the authoritative board.

const DEFAULT_UNITS := [
	"res://src/unit/definitions/marine.tres", "res://src/unit/definitions/mage.tres",
	"res://src/unit/definitions/scout.tres", "res://src/unit/definitions/zergling.tres",
]
const FOLDER := "user://mistakes"
const REVISION := "offline-handwritten-v1"


# Also detect local changes to the source checkout. Packaged builds use
# the explicit compatibility revision and engine version.
static func revision() -> String:
	var sources := [
		"res://src/battle/turn_execution_core.gd", "res://src/global/actions.gd",
		"res://src/global/hex_grid.gd",
	]
	if not FileAccess.file_exists(sources[0]):
		return REVISION
	for folder in ["res://src/simulation", "res://src/unit/definitions", "res://src/battle/ai"]:
		for name in DirAccess.get_files_at(folder):
			if name.ends_with(".gd") or name.ends_with(".tres"):
				sources.append(folder.path_join(name))
	sources.append_array(["res://tools/vanguard_depth.gd", "res://tools/vanguard_strength.gd",
			"res://src/battle/arena_playtest_scenario.gd"])
	var hashes := ""
	for path in sources:
		hashes += FileAccess.get_sha256(path)
	return REVISION + "-" + hashes.sha256_text().left(16)


static func capture(turn: int, state: Dictionary, actions: Dictionary, decision: Dictionary, outcome: Dictionary, human: String) -> Dictionary:
	var ai: String = decision.observation.observer_group
	var orders := {ai: decision.actions, human: []}
	for action in actions.get(human, []):
		var order: Dictionary = action.duplicate(true)
		if Actions.get_action_type(order.action_key) not in TurnExecutionCore.MOVE_TYPES:
			order.path = []
		orders[human].append(order)
	var settings: Dictionary = decision.settings.duplicate(true)
	settings.erase("fixed_other_group_actions")
	var diagnostics: Dictionary = decision.get("diagnostics", {})
	var report := {
		"engine": Engine.get_version_info().string,
		"scenario": "default", "pool": "diagnostic",
		"training_allowed": false, "evaluation_allowed": false,
		"turn": turn, "opponent": ai, "human": human,
		"observation": decision.observation, "settings": settings,
		"seed": settings.get("exploration_seed", 0), "orders": orders,
		"diagnostics": diagnostics, "simulations": diagnostics.get("simulations_run", 0),
		"completed_stage": decision.get("completed_stage", 0 if diagnostics.is_empty() else 2),
		"fallback": decision.get("fallback", ""), "outcome": outcome,
		"after": GameplayAI._player_view(state, human), "note": "",
	}
	if settings.get("confirmed_losses", false):
		report.policy_identity = ArenaPlaytestScenario.policy_identity(ArenaPlaytestScenario.SENTINEL)
		report.delivery = "offline_expert"
	for key in ["budget_ms", "elapsed_usec", "completed_usec", "early_submit"]:
		if key in decision:
			report[key] = decision[key]
	return report.duplicate(true)


static func save(report: Dictionary) -> String:
	if DirAccess.make_dir_recursive_absolute(FOLDER) != OK:
		return ""
	report.revision = revision()
	var path := FOLDER.path_join("%s-%016d.json" % [Time.get_datetime_string_from_system().replace(":", "-"), Time.get_ticks_usec()])
	var file := FileAccess.open(path, FileAccess.WRITE)
	var saved := report.duplicate(true)
	for track in saved.observation.get("tracks", {}).values():
		track.cells = Array(track.cells).map(func(cell): return [cell.x, cell.y])
	if not file or not file.store_string(JSON.stringify(saved, "  ", false, true)):
		return ""
	file.close()
	return path


# JSON numbers load as floats. Restore integer coordinates, unit IDs and
# the sighting map's integer keys before handing the view to the planner.
static func _restore(value):
	if value is float and value == floor(value):
		return int(value)
	if value is Array:
		return value.map(_restore)
	if value is Dictionary:
		var copy := {}
		for key in value:
			copy[key] = _restore(value[key])
		return copy
	return value


static func _valid_expert(report: Dictionary) -> bool:
	var profile := ArenaPlaytestScenario.SENTINEL
	var pin := ArenaPlaytestScenario.policy_identity(profile)
	var expected := ArenaPlaytestScenario.search_settings(profile, "handwritten")
	expected.erase("fixed_other_group_actions")
	if report.get("policy_identity") != pin or report.settings != expected \
			or report.get("delivery") != "offline_expert" or report.get("scenario") != "default" \
			or report.get("budget_ms") != pin.deadline_ms or report.get("seed") != expected.exploration_seed:
		return false
	if [report.human, report.opponent] not in [["terran", "zerg"], ["zerg", "terran"]] \
			or report.observation.get("observer_group") != report.opponent:
		return false
	var limit: int = pin.deadline_ms * 1000
	if not report.get("completed_usec") is int or not report.get("elapsed_usec") is int \
			or report.completed_usec < 0 or report.completed_usec > limit or report.elapsed_usec < report.completed_usec \
			or report.get("early_submit") != (report.elapsed_usec < limit):
		return false
	if report.completed_stage == 0:
		return report.fallback in ["rest", "live_options"] and report.get("diagnostics") == {} and report.get("simulations") == 0
	if report.completed_stage not in [1, 2] or report.fallback != "" or not report.get("diagnostics") is Dictionary:
		return false
	var diagnostics: Dictionary = report.diagnostics
	return diagnostics.has("depth") == (report.completed_stage == 2) and diagnostics.get("simulations_run") == report.get("simulations")


static func replay(path: String) -> String:
	var record = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not record is Dictionary:
		return "Cannot read report."
	if record.get("revision") != revision() or record.get("engine") != Engine.get_version_info().string:
		return "Incompatible revision. Open with %s on Godot %s." % [record.get("revision", "unknown"), record.get("engine", "unknown")]
	if not record.get("observation") is Dictionary or not record.get("settings") is Dictionary or not record.get("orders") is Dictionary:
		return "Incomplete report."
	if record.settings.get("evaluator") != "handwritten" or record.settings.has("fixed_other_group_actions"):
		return "Unsupported opponent settings."
	for key in ["turn", "completed_stage", "opponent", "human", "fallback"]:
		if not record.has(key):
			return "Incomplete report."
	if not record.orders.get(record.opponent) is Array or not record.observation.get("last_seen") is Dictionary:
		return "Missing orders or sightings."
	if not record.observation.get("groups") is Array:
		return "Missing groups."
	for side in record.observation.groups:
		if not side is Dictionary or not side.get("units") is Array:
			return "Invalid group."
		for unit in side.units:
			if not unit is Dictionary or unit.get("def_path") not in DEFAULT_UNITS:
				return "Unsupported unit."
	var report: Dictionary = _restore(record)
	var expert: bool = report.has("policy_identity") or report.has("delivery") or report.settings.has("vanguard_depth")
	if expert and not _valid_expert(report):
		return "Invalid Expert identity or delivery."
	var view: Dictionary = report.observation
	var history := {}
	for key in view.last_seen:
		history[int(key)] = view.last_seen[key]
	view.last_seen = history
	if view.has("tracks"):
		if not view.tracks is Dictionary:
			return "Invalid tracks."
		var tracks := {}
		for id in view.tracks:
			if not id.is_valid_int() or not view.tracks[id] is Dictionary:
				return "Invalid track."
			var track: Dictionary = view.tracks[id]
			if not track.get("age") is int or track.age < 0 or not track.get("cells") is Array \
					or not track.get("unit") is Dictionary or track.unit.get("def_path") not in DEFAULT_UNITS:
				return "Invalid track."
			var cells: Array[Vector2i] = []
			for cell in track.cells:
				if not cell is Array or cell.size() != 2 or not cell[0] is int or not cell[1] is int:
					return "Invalid track cell."
				cells.append(Vector2i(cell[0], cell[1]))
			track.cells = cells
			tracks[int(id)] = track
		view.tracks = tracks
	var stage := "Stage %d" % report.completed_stage
	var reproduced := []
	match report.fallback:
		"rest", "live_options":
			reproduced = preload("res://src/battle/ai/interruptible_planner.gd").rest_orders(view, report.opponent)
		"":
			var poll := -1
			if report.settings.get("vanguard_depth", false) and report.completed_stage == 2:
				if not report.get("diagnostics") is Dictionary or not report.diagnostics.get("depth") is Dictionary:
					return "Invalid refinement diagnostics."
				var depth: Dictionary = report.diagnostics.depth
				if not depth.get("deadline_poll") is int or depth.deadline_poll < 0 \
						or (depth.deadline_poll > 0) != (depth.get("stop") == "deadline"):
					return "Invalid refinement deadline."
				poll = depth.deadline_poll
			var decision := GameplayAI.choose_actions(view, report.opponent, report.human, report.settings)
			if not decision.valid:
				return "The saved decision could not be reproduced."
			if poll >= 0:
				decision.observation = view
				decision = GameplayAI.refine_vanguard(decision, report.opponent, report.human, Time.get_ticks_usec(), Callable(), poll)
				if not decision.valid:
					return "The saved refinement could not be reproduced."
				stage = "Vanguard"
			if expert:
				var root: int = decision.diagnostics.get("base_simulations", decision.diagnostics.simulations_run)
				if root > ArenaPlaytestScenario.ROOT_SIMULATIONS or decision.diagnostics.simulations_run != report.simulations \
						or root != report.diagnostics.get("base_simulations", report.simulations) \
						or decision.diagnostics.get("depth", {}).get("total_simulations", 0) != report.diagnostics.get("depth", {}).get("total_simulations", 0):
					return "Invalid Expert work."
			reproduced = decision.actions
		_:
			return "Unknown fallback."
	var same: bool = reproduced == report.orders[report.opponent]
	return "%s · Turn %d · %s · %s\nRecorded %s\nReplayed %s" % [
		"Orders match" if same else "Orders differ", report.turn, report.opponent,
		stage if report.fallback == "" else report.fallback,
		JSON.stringify(report.orders[report.opponent]), JSON.stringify(reproduced)]
