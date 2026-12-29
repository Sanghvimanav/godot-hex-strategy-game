extends "res://tools/economy_transfer.gd"
## Share the Arena JSON request and exclusive output path convention.


func evaluate(request: Dictionary, _output_path := "") -> Dictionary:
	return preload("res://tools/tactical_puzzles.gd").run(request)
