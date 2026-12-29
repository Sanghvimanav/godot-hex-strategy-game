extends RefCounted
const Puzzles = preload("res://tools/tactical_puzzles.gd")
const Positions = preload("res://tools/tactical_puzzle_positions.gd")
const Planner = preload("res://src/battle/ai/interruptible_planner.gd")


static func _race() -> Dictionary:
	var world: Dictionary = Positions.position("command_race").world
	world.hex_radius = 1
	world.command_hexes = {"terran": [1, 0], "zerg": [-1, 0]}
	var marine: Dictionary = world.groups[0].units[0]
	marine.cell = [-1, 0]
	marine.health = 2
	marine.def_path = "res://tools/paired_short.tres"
	marine.energy = 2
	marine.max_energy = 2
	world.groups[1].units[0].cell = [1, 0]
	return world


static func _play(world: Dictionary, settings: Dictionary, age := 0) -> Dictionary:
	var planner := GameplayAI.new()
	if age > 0:
		for turn in [1, 2]:
			var past := world.duplicate(true)
			past.groups[1].units[0].cell = [5, 0]
			if turn <= 3 - age:
				past.groups[1].units[1].cell = [1, 0]
			planner.observe(past, "pair", turn, "terran", settings)
	var result := planner.plan_turn(world, "pair", 3 if age else 1, "terran", "zerg", settings)
	if not result.valid:
		return {}
	var reply := Planner.rest_orders(world, "zerg")
	var row := Puzzles.evaluate(world, "terran", result.actions, [reply])
	if row.is_empty():
		return {}
	for alternative in row.alternatives:
		if alternative.orders == row.best_orders[0]:
			row.best_outcome = alternative.outcomes[0]
			break
	row.proposal = result.diagnostics.get("learned_proposal", {})
	if settings.has("proposal_checkpoint") and row.proposal.is_empty():
		return {}
	row.world = world
	row.turn = 3 if age else 1
	row.observation = result.observation
	row.orders = result.actions
	row.reply = reply
	return row


static func _positions() -> Dictionary:
	var short := _race()
	var dash := short.duplicate(true)
	dash.groups[0].units[0].def_path = "res://tools/paired_dash.tres"
	var tired := dash.duplicate(true)
	tired.groups[0].units[0].energy = 1
	var pairs := {"movement_range": [short, dash], "energy": [tired, dash]}
	var near: Dictionary = Positions.position("crossfire").world
	near.groups[0].units.pop_front()
	near.groups[1].units[0].health = 1
	near.groups[0].units[0].cell = [1, 0]
	var far := near.duplicate(true)
	far.groups[0].units[0].cell = [2, 0]
	pairs.defender_distance = [near, far]

	var left: Dictionary = Positions.position("coordination").world
	left.groups[1].units[1].cell = [-1, 0]
	left.groups[0].units[1].cell = [-2, 0]
	var right := left.duplicate(true)
	right.groups[0].units[1].cell = [2, 0]
	pairs.friendly_support = [left, right]

	var hidden: Dictionary = Positions.position("coordination").world
	hidden.groups[0].units.pop_front()
	hidden.groups[0].units[0].cell = [4, 0]
	hidden.groups[1].units[0].cell = [6, 0]
	hidden.groups[1].units[1].cell = [0, 0]
	pairs.sighting_age = [hidden, hidden]
	return pairs


static func _different(a: Array, b: Array) -> bool:
	return a.size() != b.size() or not a.all(b.has)


static func run(settings: Dictionary) -> Dictionary:
	var _definitions := preload("res://tools/arena_resources.gd").unit_definitions()
	var suite := {"pool": "diagnostic", "pairs": {}}
	var positions := _positions()
	for fact in positions:
		var before := _play(positions[fact][0], settings, 1 if fact == "sighting_age" else 0)
		var after := _play(positions[fact][1], settings, 2 if fact == "sighting_age" else 0)
		if before.is_empty() or after.is_empty():
			return {}
		var enabled := settings.has("proposal_checkpoint")
		suite.pairs[fact] = {"before": before, "after": after,
			"prediction_changed": _different(before.proposal.actions, after.proposal.actions) if enabled else null,
			"score_changed": before.proposal.score != after.proposal.score if enabled else null,
			"orders_changed": _different(before.orders, after.orders),
			"consequences_changed": before.selected != after.selected or before.casualties != after.casualties,
			"best_changed": not before.best_orders.any(after.best_orders.has)}
	return suite
