extends Node
## One decision per profile and seat. No turns are submitted or advanced.


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var plan: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var rows := []
	for opening in plan.seeds:
		var state := PureStateArenaSuite.build_generated_state(int(opening), "validation")
		for seat in ["terran", "zerg"]:
			var row := {"seed": int(opening), "seat": seat, "start_sha256": PureStateHash.hash_state(state)}
			for role in ["champion", "challenger"]:
				var profile: Dictionary = plan[role]
				var settings := GameplayAI.handwritten_settings(8, int(profile.own), 8, int(profile.replies))
				settings.merge(profile.get("flags", {}), true)
				settings.trace_replacements = true
				var opponent := "zerg" if seat == "terran" else "terran"
				var decision := GameplayAI.new().plan_turn(state.duplicate(true), "rollout", 1, seat, opponent, settings)
				if not decision.valid:
					get_tree().quit(1)
					return
				row[role] = {
					"actions": decision.actions,
					"simulations": decision.diagnostics.simulations_run,
					"trace": decision.diagnostics.get("replacement_trace", {}),
				}
			rows.append(row)
	var output := FileAccess.open(args[1], FileAccess.WRITE)
	output.store_string(JSON.stringify({"engine": Engine.get_version_info().string, "rows": rows}, "", true, true))
	output.close()
	get_tree().quit()
