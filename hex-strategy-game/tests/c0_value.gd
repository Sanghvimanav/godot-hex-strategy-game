extends "res://tests/spatial_observation.gd"
const Model = preload("res://src/battle/ai/c0_value.gd")


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var model: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var samples := []
	if Model.valid(model):
		for side in ["terran", "zerg"]:
			var world := Tactical.opening(1)
			for distance in [0, 5]:
				world.groups[0].units[0].cell = [0, 0]
				world.groups[1].units[0].cell = [distance, 0]
				var view := GameplayAI.new().observe(world, "probe", 1, side)
				view.turn_number = 1
				var sample := _sample(view)
				sample.prediction = Model.predict(model, view)
				samples.append(sample)
	var file := FileAccess.open(args[1], FileAccess.WRITE)
	file.store_string(JSON.stringify(samples, "", true, true))
	file.close()
	get_tree().quit()
