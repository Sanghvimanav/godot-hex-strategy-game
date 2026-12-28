extends Node
## Fixed public one-turn fixtures only. No external maps, settings or code.

const RULES = preload("res://src/simulation/pure_state_command_hex_rules.gd")
const SIDES := ["terran", "zerg"]
const IDENTITY := {
	"benchmark": "decisive_full_game", "arena_suite_version": 1, "map_profile": "synthetic_duel_v1"
}


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 1 or args[0] not in ["identity", "900000", "900001"]:
		get_tree().quit(1)
		return
	var result := IDENTITY.duplicate()
	if args[0] != "identity":
		var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
		result.games = []
		for seat in 2:
			var game := _duel(seat, -1 if args[0] == "900000" else -4)
			if game.is_empty():
				get_tree().quit(1)
				return
			result.games.append(game)
	print("PUBLIC_DUELS=", JSON.stringify(result))
	get_tree().quit()


static func _group(index: int, x: int) -> Dictionary:
	var path := "res://src/unit/definitions/%s.tres" % ["marine", "zergling"][index]
	var stats := TurnExecutionCore.get_unit_def(path)
	return {"name": SIDES[index], "resources": {"people": index + 1}, "units": [{
		"cell": [x, 0], "unit_id": index + 1, "def_path": path,
		"health": 1 if index else stats.max_health, "max_health": stats.max_health,
		"energy": stats.start_energy, "max_energy": stats.max_energy,
		"is_active": true, "effects": [],
	}]}


static func _duel(challenger: int, x: int) -> Dictionary:
	var state := {"hex_radius": 5, "groups": [_group(0, 0), _group(1, x)], "tile_resources": {}}
	var entry := {"state_before": state, "observations": {}, "settings": {}, "timings": {},
		"command_hex_capture_completed": {"terran": false, "zerg": false}}
	var orders := {}
	for i in 2:
		var side: String = SIDES[i]
		var width := 2 if i == challenger else 4
		var settings := GameplayAI.handwritten_settings(8, width, 8, width)
		var start := Time.get_ticks_usec()
		var decision := GameplayAI.new().plan_turn(state, "public", 1, side, SIDES[1-i], settings)
		entry.timings[side] = (Time.get_ticks_usec() - start) / 1000.0
		if not decision.valid or decision.actions.size() != 1:
			return {}
		var view: Dictionary = decision.observation
		if decision.actions[0] not in PureStateLegalActions.get_legal_actions(view, i + 1):
			return {}
		entry.observations[side] = view
		entry.settings[side] = decision.settings
		entry[side + "_search_simulations"] = decision.diagnostics.simulations_run
		entry[side + "_actions"] = decision.actions
		orders[side] = decision.actions
	entry.state_after = PureStateSimulator.simulate_turn(state, orders).next_state
	entry.alive_after = RULES.alive_counts(entry.state_after, "terran", "zerg")
	entry.outcome = RULES.elimination_outcome(entry.state_after, "terran", "zerg")
	return entry
