extends "res://tools/economy_transfer.gd"
## Development-only E05. Reuse the normal clock, seat validation and full replay.
var slot: String


func evaluate(request: Dictionary, output_path := "") -> Dictionary:
	if request.get("slot") not in ["disabled", "last", "protected"] or request.get("map_profile") != COMPARISON:
		return {}
	slot = request.slot
	var base := request.duplicate()
	base.erase("slot")
	return super.evaluate(base, output_path)


func play_game(pair: Dictionary, challenger: int, saved: Dictionary) -> Dictionary:
	var settings: Dictionary = pair.roster.learned.settings
	settings.audit_proposal_replies = true
	if slot == "disabled":
		settings.erase("proposal_checkpoint")
	elif slot == "protected":
		settings.protect_command_shots = true
	pair.slot = slot
	pair.cap = mini(pair.cap, 30)
	var game := super.play_game(pair, challenger, saved)
	if game.is_empty():
		return {}
	if challenger == 0:
		game.interception = _interception(settings)
		if game.interception.is_empty():
			return {}
	var side: String = game.challenger_group
	var other: String = game.champion_group
	for row in game.history:
		row.displaced_win = false
		if slot == "disabled":
			continue
		var plans: Array = row.proposals[side].plans
		var removed: Array = row.control.candidates.filter(func(team):
			return not plans.any(func(plan): return team.size() == plan.actions.size() and team.all(plan.actions.has)))
		if removed.size() != int(row.learned.replaced):
			return {}
		if removed:
			# After both seats committed, replay only the removed plan against
			# the actual simultaneous reply. Never feed the result to a seat.
			var orders := {side: removed.front(), other: row[other + "_actions"]}
			var turn := PureStateSimulator.simulate_turn(row.state_before, orders)
			row.displaced_win = turn.outcome.winner == side
	return game


func _interception(settings: Dictionary) -> Dictionary:
	const Positions = preload("res://tools/tactical_puzzle_positions.gd")
	const Puzzles = preload("res://tools/tactical_puzzles.gd")
	var puzzle := Positions.position("interception")
	var baseline := settings.duplicate()
	baseline.erase("proposal_checkpoint")
	var off := GameplayAI.new().plan_turn(puzzle.world, "shot", 1, "terran", "zerg", baseline)
	var on := GameplayAI.new().plan_turn(puzzle.world, "shot", 1, "terran", "zerg", settings)
	if not on.valid or not off.valid or on.diagnostics.audit_replies != off.diagnostics.audit_replies:
		return {}
	var answer := Puzzles.evaluate(puzzle.world, "terran", on.actions, [puzzle.orders.zerg])
	if answer.is_empty():
		return {}
	var wins: Array = answer.alternatives.filter(func(item): return item.score == 1)
	var lost: Array = wins.filter(func(item):
		return off.diagnostics.ranked_results.any(func(plan): return item.orders == plan.actions) \
			and not on.diagnostics.ranked_results.any(func(plan): return item.orders == plan.actions))
	return {"won": answer.selected[0].winner == "terran", "displaced_win": not lost.is_empty(),
		"actions": on.actions, "proposal": on.diagnostics.get("learned_proposal", {}),
		"replies": on.diagnostics.audit_replies}
