extends RefCounted

const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Orders = preload("res://tests/test_safe_exit.gd")
const Plans = preload("res://src/simulation/coordinated_plans.gd")


static func run_all(tests: Node) -> bool:
	var hydra := Fixtures._make_unit(1, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var ling := Fixtures._make_unit(2, "res://src/unit/definitions/zergling.tres", Vector2i(1, -1))
	var scout := Fixtures._make_unit(3, "res://src/unit/definitions/scout.tres", Vector2i(2, 0))
	var world := {
		"hex_radius": 4, "tile_resources": {},
		"groups": [{"name": "zerg", "units": [hydra, ling]}, {"name": "terran", "units": [scout]}],
	}
	var state := GameplayAI.new().observe(world, "support", 1, "zerg")
	var shot := Orders._order(state, 3, "attack_ray", [1, 0])
	var counter := Orders._order(state, 1, "attack_hydralisk", [2, 0])
	var advance := Orders._order(state, 2, "fast_move", [1, 0])
	var pool := []
	for cell in [[0, 2], [-2, 0], [0, -2]]:
		var blind := Orders._order(state, 1, "attack_hydralisk", cell)
		pool.append({"actions": [blind, advance], "proposal_score": 0.0})
	if shot.is_empty() or counter.is_empty() or advance.is_empty() or pool.any(func(row): return row.actions.front().is_empty()):
		tests._fail("invalid support fixture")
		return false
	var replies := [{"actions": [shot]}]
	var saved := pool.duplicate(true)
	var revised := Plans.revise(state, "zerg", pool, replies)
	if saved != pool or revised.size() != pool.size() or revised.slice(0, 2) != pool.slice(0, 2) \
			or Plans.revise(state, "zerg", pool, replies) != revised or Plans.revise(world, "zerg", pool, replies) != pool:
		tests._fail("coordination requires an observation and preserves the original pool, pursuit and width")
		return false
	var actions: Array = revised.back().actions
	if actions[0] != counter or actions[1] == advance or actions[1] not in PureStateLegalActions.get_legal_actions(state, 2) \
			or revised.back().intent != PureStatePlanIntents.classify_plan(state, "zerg", actions):
		tests._fail("expected a legal sidestep paired with a direct stun")
		return false
	var turn := PureStateSimulator.simulate_turn(state, {"zerg": actions, "terran": [shot]})
	if TurnExecutionCore.find_unit_by_id(turn.next_state, 2).unit.health != ling.health \
			or TurnExecutionCore.find_unit_by_id(turn.next_state, 3).unit.health != scout.health - 1:
		tests._fail("sidestep must evade while the ally hits the shooter")
		return false
	# If the first dodge would leave a fragile companion on the same
	# target, start with the alternate companion order before sidestepping.
	var worker := Fixtures._make_unit(4, "res://src/unit/definitions/shardling.tres", Vector2i.ZERO)
	var pair := state.duplicate(true)
	pair.groups[0].units = [worker, ling.duplicate(true)]
	pair.groups[0].units[1].health = 1
	var crossing := Orders._order(pair, 4, "move_short", [1, 0])
	var split := Orders._order(pair, 2, "fast_move", [2, -1])
	var rows := [{"actions": [crossing, advance], "proposal_score": 10.0},
			{"actions": [crossing, split], "proposal_score": 5.0},
			{"actions": [crossing, advance], "proposal_score": 1.0}]
	var dodge := Plans.revise(pair, "zerg", rows, replies)
	if crossing.is_empty() or split.is_empty() or dodge.back().actions[0] == crossing or dodge.back().actions[1] != split:
		tests._fail("the dodge should move both units clear of the shot")
		return false
	var aimed := Orders._order(state, 3, "attack_ray", [0, 0])
	if aimed.is_empty():
		tests._fail("invalid stun trade fixture")
		return false
	for response in [[], [{"actions": [aimed]}]]:
		var trade := Plans.revise(state, "zerg", pool, response)
		if trade.back().actions != [counter, advance]:
			tests._fail("offer a direct stun even under survivable fire or omitted stationary replies")
			return false
	ling.cell = [1, 0]
	state = GameplayAI.new().observe(world, "support", 2, "zerg")
	var contact := Orders._order(state, 2, "fast_move", [2, 0])
	for row in pool:
		row.actions[1] = contact
	var supported := Plans.revise(state, "zerg", pool, [])
	if contact.is_empty() or supported.back().actions != [counter, contact]:
		tests._fail("friendly contact does not block a covering stun")
		return false
	turn = PureStateSimulator.simulate_turn(state, {"zerg": supported.back().actions, "terran": []})
	if TurnExecutionCore.find_unit_by_id(turn.next_state, 2).unit.health != ling.health:
		tests._fail("covering fire must leave the friendly unit unharmed")
		return false
	state.command_hexes = {"zerg": [-3, 0], "terran": [3, 0]}
	var race := pool.duplicate(true)
	var retreat := Orders._order(state, 2, "fast_move", [0, 0])
	race[0].actions[1] = retreat
	race[1].actions[1] = retreat
	if retreat.is_empty() or Plans.revise(state, "zerg", race, []) != race:
		tests._fail("a defensive stun must preserve the sole advancing plan")
		return false
	race[1].actions[1] = contact
	if Plans.revise(state, "zerg", race, []).back().actions != [counter, retreat]:
		tests._fail("a second advancing plan frees the replacement slot")
		return false
	tests._pass("joint evasive movement and covering stun")
	return true
