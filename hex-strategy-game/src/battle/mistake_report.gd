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
	if not file or not file.store_string(JSON.stringify(report, "  ", false, true)):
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
	var view: Dictionary = report.observation
	var history := {}
	for key in view.last_seen:
		history[int(key)] = view.last_seen[key]
	view.last_seen = history
	var reproduced := []
	match report.fallback:
		"rest", "live_options":
			reproduced = preload("res://src/battle/ai/interruptible_planner.gd").rest_orders(view, report.opponent)
		"":
			var decision := GameplayAI.choose_actions(view, report.opponent, report.human, report.settings)
			if not decision.valid:
				return "The saved decision could not be reproduced."
			reproduced = decision.actions
		_:
			return "Unknown fallback."
	var same: bool = reproduced == report.orders[report.opponent]
	return "%s · Turn %d · %s · %s\nRecorded %s\nReplayed %s" % [
		"Orders match" if same else "Orders differ", report.turn, report.opponent,
		"Stage %d" % report.completed_stage if report.fallback == "" else report.fallback,
		JSON.stringify(report.orders[report.opponent]), JSON.stringify(reproduced)]
