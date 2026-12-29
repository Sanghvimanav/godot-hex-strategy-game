extends RefCounted

const Puzzles = preload("res://tools/tactical_puzzles.gd")
const Planner = preload("res://src/battle/ai/interruptible_planner.gd")


static func run_all(tests: Node) -> bool:
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var world := preload("res://tools/tactical_six.gd").opening(1)
	var marine: Dictionary = world.groups[0].units[0]
	var ling: Dictionary = world.groups[1].units[0]
	world.groups[0].units = [marine]
	world.groups[1].units = [ling]
	marine.cell = [5, 0]
	ling.cell = [6, 0]
	ling.health = 1
	var orders := Planner.rest_orders(world, "terran")
	var replies := [Planner.rest_orders(world, "zerg")]
	var report := Puzzles.evaluate(world, "terran", orders, replies)
	if report.verdict != "missed_defense" or report.selected[0].termination_reason != "command_hex_capture" \
			or report.best_orders.size() < 2:
		tests._fail("Rest concedes Command when multiple Marine shots can win")
		return false
	for defense in report.best_orders:
		var replay := Puzzles.evaluate(world, "terran", defense, replies)
		if replay.verdict != "best" or replay.selected[0].winner != "terran":
			tests._fail("Every tied defense wins by elimination")
			return false
	marine.cell = [2, 0]
	report = Puzzles.evaluate(world, "terran", Planner.rest_orders(world, "terran"), replies)
	if report.verdict != "forced_loss":
		tests._fail("The same Command hold beats every distant Marine defense")
		return false
	var distant := Planner.rest_orders(world, "terran")
	for invalid in [[], [[]], [orders], [replies[0] + replies[0]]]:
		if not Puzzles.evaluate(world, "terran", distant, invalid).is_empty():
			tests._fail("Require complete legal opposing orders before adjudication")
			return false
	if not Puzzles.evaluate(world, "terran", orders, replies).is_empty():
		tests._fail("Stale selections cannot receive credit")
		return false
	var suite := Puzzles.run({"own_max_plans": 2, "opponent_max_plans": 2})
	if suite.get("pool") != "diagnostic":
		tests._fail("Keep puzzles separate from train and evaluation openings")
		return false
	for skill in ["flanking", "crossfire", "interception", "retreat", "command_race",
			"invisible_threat", "sacrifice", "coordination", "repetition", "three_vs_one"]:
		for side in ["terran", "zerg"]:
			var row: Dictionary = suite.by_skill.get(skill, {}).get(side, {})
			if row.is_empty() or row.selected.size() != 1 or row.orders.is_empty():
				tests._fail("Missing legal replay for %s / %s" % [skill, side])
				return false
	var rows: Dictionary = suite.by_skill
	if rows.invisible_threat.terran.verdict != "forced_loss" \
			or not rows.invisible_threat.terran.visible_enemies.is_empty() \
			or rows.repetition.terran.turn != 4:
		tests._fail("A hidden Command hold and three prior rests survive replay")
		return false
	if rows.retreat.terran.best_orders.size() != 6:
		tests._fail("The Excavator can dodge the shot in six directions")
		return false
	const Positions = preload("res://tools/tactical_puzzle_positions.gd")
	for skill in ["sacrifice", "crossfire", "coordination", "command_race"]:
		var puzzle := Positions.position(skill)
		var replay := Puzzles.evaluate(puzzle.world, "terran", puzzle.orders.terran, [puzzle.orders.zerg])
		var outcome: Dictionary = replay.selected[0]
		if skill == "command_race":
			if not outcome.draw or outcome.termination_reason != "simultaneous_command_hex_capture":
				tests._fail("Holding both Commands draws")
				return false
		elif outcome.winner != "terran" or (skill == "sacrifice" and 1 not in replay.casualties[0]):
			tests._fail("The scripted %s wins, even with the Marine sacrifice" % skill)
			return false
	# A synthetic linear proposal moves toward home, displacing the only winning shot.
	const Arena = preload("res://src/battle/arena_playtest_scenario.gd")
	var interception := Positions.position("interception")
	var model := {"format": "tactical_orders_v1", "epoch": 1, "rows": 1, "parent": null,
		"plan_sha256": "0".repeat(64), "source_id": "fixture", "datasets": {"fixture": []},
		"ancestry": [], "weights": [1,0,0,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0]}
	var file := FileAccess.create_temp(FileAccess.READ_WRITE, "interception", "json")
	file.store_string(JSON.stringify(model))
	file.flush()
	var settings := Arena.search_settings(Arena.SENTINEL, "handwritten")
	var path := file.get_path_absolute()
	settings.proposal_checkpoint = {"path": path, "sha256": FileAccess.get_sha256(path)}
	var last := GameplayAI.new().plan_turn(interception.world, "last", 1, "terran", "zerg", settings)
	settings.protect_command_shots = true
	var guard := GameplayAI.new().plan_turn(interception.world, "guard", 1, "terran", "zerg", settings)
	var answer := Puzzles.evaluate(interception.world, "terran", guard.actions, [interception.orders.zerg])
	if not last.valid or not guard.valid or not last.diagnostics.learned_proposal.replaced \
			or last.diagnostics.learned_proposal != guard.diagnostics.learned_proposal \
			or last.diagnostics.ranked_results.size() != 4 or guard.diagnostics.ranked_results.size() != 4 \
			or answer.best_orders.has(last.actions) or answer.selected[0].winner != "terran":
		tests._fail("Only the opt-in slot rule preserves the winning interception at fixed width")
		return false
	return true
