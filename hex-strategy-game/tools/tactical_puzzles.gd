extends RefCounted
## One-turn synthetic diagnostics. Evaluate every legal team order against
## the same declared replies. An unfinished branch is no proof of a win.
const SIDES := ["terran", "zerg"]


static func _teams(view: Dictionary, side: String) -> Array:
	var teams := [[]]
	for group in view.groups:
		if group.name != side:
			continue
		for unit in group.units:
			var options := PureStateLegalActions.get_legal_actions(view, unit.unit_id)
			if options.is_empty():
				continue
			var expanded := []
			for team in teams:
				for action in options:
					expanded.append(team + [action])
			teams = expanded
	return teams


static func evaluate(world: Dictionary, side: String, orders: Array, replies: Array) -> Dictionary:
	const Dev = preload("res://tools/full_game_dev.gd")
	if side not in SIDES or replies.is_empty():
		return {}
	var other: String = SIDES[1 - SIDES.find(side)]
	var view := GameplayAI.new().observe(world, "diagnostic", 1, side)
	var opponent := GameplayAI.new().observe(world, "diagnostic", 1, other)
	var submitted = Dev._legal_orders(view, side, orders)
	if submitted == null:
		return {}
	var legal := []
	for reply in replies:
		var validated = Dev._legal_orders(opponent, other, reply)
		if validated == null:
			return {}
		legal.append(validated)
	var best := -2
	var chosen := -2
	var report := {"best_orders": [], "alternatives": [], "casualties": []}
	for team in _teams(view, side):
		var selected: bool = team.all(func(action): return action in submitted)
		var outcomes := []
		var score := 1
		for reply in legal:
			var resolved := PureStateSimulator.simulate_turn(world, {side: team, other: reply})
			if selected:
				report.casualties.append(resolved.recording.get("died_ids", []))
			var outcome: Dictionary = resolved.outcome
			outcomes.append(outcome)
			score = mini(score, 1 if outcome.winner == side else (-1 if outcome.winner == other else 0))
		report.alternatives.append({"orders": team, "outcomes": outcomes, "score": score})
		if selected:
			report.selected = outcomes
			chosen = score
		if score > best:
			best = score
			report.best_orders.clear()
		if score == best:
			report.best_orders.append(team)
	if best == -1:
		# Simultaneous orders. A different counter for each plan cannot
		# establish that one opponent plan forces the loss.
		report.verdict = "no_safe_order"
		for index in replies.size():
			if report.alternatives.all(func(row): return row.outcomes[index].winner == other):
				report.verdict = "forced_loss"
				report.forcing_reply = replies[index]
				break
	elif chosen == -1:
		report.verdict = "missed_defense"
	else:
		report.verdict = "best" if chosen == best else "missed_win"
	return report


static func run(settings: Dictionary) -> Dictionary:
	const Positions = preload("res://tools/tactical_puzzle_positions.gd")
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var suite := {"pool": "diagnostic", "by_skill": {}}
	for skill in Positions.CASES:
		var puzzle := Positions.position(skill)
		if puzzle.is_empty():
			return {}
		var seats := {}
		for index in 2:
			var side: String = SIDES[index]
			var other: String = SIDES[1 - index]
			var planner := GameplayAI.new()
			var turn := 1
			for before in puzzle.history:
				planner.observe(before, skill, turn, side, settings)
				turn += 1
			var result := planner.plan_turn(puzzle.world, skill, turn, side, other, settings)
			if not result.valid:
				return {}
			var row := evaluate(puzzle.world, side, result.actions, [puzzle.orders[other]])
			if row.is_empty():
				return {}
			row.turn = turn
			row.visible_enemies = []
			for group in result.observation.groups:
				if group.name == other:
					for unit in group.units:
						row.visible_enemies.append(unit.unit_id)
			row.orders = result.actions
			row.reply = puzzle.orders[other]
			row.proposal = result.diagnostics.get("learned_proposal", {})
			seats[side] = row
		suite.by_skill[skill] = seats
	return suite
