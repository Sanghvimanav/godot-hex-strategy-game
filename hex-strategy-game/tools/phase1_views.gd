extends Node
## Project only explicitly selected, private, pre-turn snapshots.
const Inputs = preload("res://src/battle/ai/proposal_inputs.gd")


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 2 or FileAccess.file_exists(args[1]):
		get_tree().quit(1)
		return
	var definitions := []
	for file in DirAccess.get_files_at("res://src/unit/definitions"):
		if file.ends_with(".tres"):
			definitions.append(load("res://src/unit/definitions/" + file))
	var games: Array = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var output := FileAccess.open(args[1], FileAccess.WRITE)
	for game in games:
		var seat := GameplayAI.new()
		for turn in game.turns:
			for group in turn.world.groups:
				for unit in group.units:
					unit.unit_id = int(unit.unit_id)
			var view := seat.observe(turn.world, game.id, int(turn.number), game.side)
			view.turn_number = int(turn.number)
			var inputs := Inputs.from_view(view)
			for group in view.groups:
				group.resources = {}
			if inputs != Inputs.from_view(view):
				get_tree().quit(2)
				return
			output.store_line(JSON.stringify({
				"id": game.id, "state": view, "inputs": inputs,
				"turn": int(turn.number)
			}))
	output.close()
	get_tree().quit()
