extends RefCounted

const Pairs = preload("res://tools/tactical_pairs.gd")
const SETTINGS := {"own_max_plans": 2, "opponent_max_plans": 2}


static func run_all(tests: Node) -> bool:
	var suite := Pairs.run(SETTINGS)
	if suite.get("pool") != "diagnostic":
		tests._fail("Pair members stay in the diagnostic pool")
		return false
	var reach: Dictionary = suite.pairs.movement_range
	if not reach.best_changed or not reach.before.best_outcome.draw \
			or reach.after.best_outcome.winner != "terran" \
			or reach.after.best_orders[0][0].action_key != "move_long":
		tests._fail("Only a two-cell dash can turn the simultaneous hold into elimination")
		return false
	for fact in ["energy", "defender_distance", "friendly_support"]:
		if not suite.pairs.has(fact):
			tests._fail("Missing isolated pair " + fact)
			return false
	var energy: Dictionary = suite.pairs.energy
	if not energy.best_changed or energy.before.world.groups[0].units[0].energy != 1 \
			or energy.after.world != reach.after.world or not energy.before.best_outcome.draw:
		tests._fail("One energy short of the same winning dash")
		return false
	var pair: Dictionary = suite.pairs.defender_distance
	if pair.best_changed or pair.before.best_outcome.winner != "terran" \
			or pair.after.best_outcome.winner != "terran" or pair.before.reply != pair.after.reply:
		tests._fail("The same shots still win at either distance against the same reply")
		return false
	var copy: Dictionary = pair.before.world.duplicate(true)
	var scout: Dictionary = copy.groups[0].units.back()
	if scout.cell != [1, 0]:
		tests._fail("Expected adjacent Scout")
		return false
	scout.cell = [2, 0]
	if copy != pair.after.world:
		tests._fail("Only the Scout moved")
		return false
	var support: Dictionary = suite.pairs.friendly_support
	if not support.best_changed or support.before.best_outcome.winner != "terran" \
			or support.after.best_outcome.winner != "terran" \
			or support.before.reply != support.after.reply:
		tests._fail("Moving the supporting Scout to the other flank forces a target swap")
		return false
	var memory: Dictionary = suite.pairs.get("sighting_age", {})
	if memory.is_empty() or memory.before.world != memory.after.world or memory.best_changed \
			or memory.before.best_outcome.winner == "zerg" or memory.after.best_outcome.winner == "zerg":
		tests._fail("A stale sighting never displaces the urgent defense")
		return false
	var older: Dictionary = memory.after.observation.duplicate(true)
	if older.last_seen[6].turn != 1 or memory.before.observation.last_seen[6].turn != 2:
		tests._fail("Turn three must recall the same unit one or two turns ago")
		return false
	older.last_seen[6].turn = 2
	if older != memory.before.observation:
		tests._fail("Only the sighting age may change")
		return false
	if reach.get("prediction_changed", false) != null:
		tests._fail("Without a model, prediction change is unavailable")
		return false
	var path := "res://tests/paired_homeward.json"
	var settings := SETTINGS.duplicate()
	settings.proposal_checkpoint = {"path": path, "sha256": FileAccess.get_sha256(path)}
	var proposed := Pairs.run(settings)
	var race: Dictionary = proposed.pairs.movement_range
	if not race.before.selected[0].draw or race.after.selected[0].winner != "terran" or race.after.casualties != [[4]]:
		tests._fail("Selected hold draws and selected dash eliminates the Zergling")
		return false
	if not race.get("orders_changed", false) or not race.get("consequences_changed", false):
		tests._fail("Selected orders and consequences are compared separately")
		return false
	if not race.prediction_changed or not race.score_changed or race.before.proposal.score != 1 \
			or race.after.proposal.score != 2 or race.after.proposal.actions[0].action_key != "move_long":
		tests._fail("The synthetic homeward model prefers the newly available dash")
		return false
	settings.proposal_checkpoint.path = "res://tests/missing-homeward.json"
	if not Pairs.run(settings).is_empty():
		tests._fail("A missing supplied model must invalidate the report")
		return false
	return true
