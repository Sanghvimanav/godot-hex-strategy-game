extends "res://tests/spatial_observation.gd"
const Value = preload("res://src/battle/ai/position_value.gd")


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var descriptor: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var model := Value.load_checkpoint(descriptor)
	descriptor.sha256 = "0".repeat(64)
	var result := {"rejects_tampering": Value.load_checkpoint(descriptor).is_empty()}
	result.unsupported = Value.predict(model, {"observer_group": "terran", "hex_radius": 6, "groups": []})
	for index in 2:
		var side: String = ["terran", "zerg"][index]
		result[side] = [_case(index, [3, 0]), _case(index, [2, 1])]
		for sample in result[side]:
			var view: Dictionary = sample.live.state.duplicate(true)
			view.player_actions = sample.submitted
			view.turn_outcome = {"winner": side if sample.enemy == [3, 0] else ""}
			sample.value = Value.predict(model, view)
	var file := FileAccess.open(args[1], FileAccess.WRITE)
	file.store_string(JSON.stringify(result, "", true, true))
	file.close()
	get_tree().quit()
