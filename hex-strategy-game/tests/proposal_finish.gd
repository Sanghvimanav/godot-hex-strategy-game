extends "res://tools/economy_transfer.gd"
## Reuse the verified rehearsal roster on a public synthetic Command hold.


func _main() -> int:
	var args := OS.get_cmdline_user_args()
	if args.size() != 2:
		return 1
	var source = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	if source.suite.map_profile != "proposal_comparison_fixture" or source.seed != 20001:
		return 1
	var pair := {"roster": source.roster, "seed": 20001, "cap": 1, "games": [],
		"suite": {"map_profile": "synthetic_command_hold"}, "initial": Tactical.opening(1)}
	pair.initial.groups[0].units[0].cell = pair.initial.command_hexes.zerg.duplicate()
	for index in 2:
		var game := play_game(pair, index, {})
		if game.get("status") != "terminal" or game.termination_reason != "command_hex_capture" \
				or game.winner_group != "terran":
			return 1
		pair.games.append(game)
	if not _save(args[1], pair):
		return 1
	var saved = JSON.parse_string(FileAccess.get_file_as_string(args[1]))
	for index in 2:
		var replay := play_game(pair, index, saved.games[index])
		if Dev._wire(replay) != saved.games[index]:
			return 1
	return 0
