extends SceneTree
## Reconstruct private opening descriptors for merge and ranked preflight.
## Never load the checkpoint, play a game or emit a world state.


func _initialize() -> void:
	# Load after autoloads are available to the suite's dependencies.
	var arena = load("res://src/simulation/pure_state_arena_suite.gd")
	var openings := []
	for base in OS.get_cmdline_user_args():
		for job in arena.get_preset("smoke", int(base)):
			if job.challenger_group == "terran":
				openings.append({
					"arena_suite_version": arena.SUITE_VERSION,
					"scenario_seed": job.scenario_seed,
					"base_scenario_id": job.base_scenario_id,
					"rotation_steps": job.rotation_steps,
					"variation_seed": job.variation_seed,
					"variation_passes": job.variation_passes,
					"max_turns": job.max_turns,
				})
	print("OPENINGS=", JSON.stringify(openings))
	quit()
