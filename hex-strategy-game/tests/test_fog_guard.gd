extends RefCounted

const Guard = preload("res://src/simulation/fog_guard.gd")
const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	var worker := Fixtures._make_unit(1, "res://src/unit/definitions/excavator.tres", Vector2i(1, 0))
	var hydra := Fixtures._make_unit(2, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var world := {
		"hex_radius": 3, "command_hexes": {"zerg": [3, 0], "terran": [-3, 0]},
		"groups": [{"name": "zerg", "units": [hydra]}, {"name": "terran", "units": [worker]}],
		"tile_resources": {},
	}
	var seat := GameplayAI.new()
	var view := seat.observe(world, "guard", 6, "zerg")
	worker.cell = [3, 0]
	var fog := seat.observe(world, "guard", 8, "zerg")
	fog.turn_number = 8
	var candidates := PureStatePlans.get_candidate_plans(fog, "zerg", 2, 2)
	var revised := Guard.revise(view, "zerg", candidates, [])
	if revised.size() != 2 or revised.front() != candidates.front() or revised.back().actions[0].end_point != [1, 0]:
		tests._fail("expected a legal return to firing range against visible approach")
		return false
	var base := PureStateEvaluator.evaluate_breakdown(fog, "zerg")
	var trial := Guard.revise(fog, "zerg", candidates, [])
	var score := Guard.adjust(fog, "zerg", trial.back().actions, [], base)
	var other := Guard.adjust(fog, "zerg", trial.front().actions, [], base)
	if trial.back().actions != revised.back().actions or score.total <= other.total or trial.back().actions[0] not in PureStateLegalActions.get_legal_actions(fog, 2):
		tests._fail("recent sighting should favor the same legal defense under fog")
		return false
	var terminal := base.duplicate()
	terminal.terminal = PureStateEvaluator.TERMINAL_WEIGHT
	if Guard.adjust(fog, "zerg", trial.back().actions, [], terminal) != terminal:
		tests._fail("guard changed a terminal evaluation")
		return false
	fog.turn_number = 10
	if Guard.revise(fog, "zerg", candidates, []) != candidates or Guard.adjust(fog, "zerg", trial.back().actions, [], base) != base:
		tests._fail("expired sighting still influenced defense")
		return false
	hydra.cell = [1, 0]
	worker.cell = [2, 0]
	var approach := seat.observe(world, "second", 1, "zerg")
	var firing := Guard.revise(approach, "zerg", PureStatePlans.get_candidate_plans(approach, "zerg", 2, 2), [])
	if not firing.any(func(row): return row.actions[0].action_key == "attack_hydralisk" and row.actions[0].end_point == [3, 0]):
		tests._fail("expected a shot covering imminent entry")
		return false
	var blind := fog.duplicate(true)
	blind.turn_number = 9
	blind.groups[0].units[0].cell = [1, 0]
	var blind_shot := PureStateLegalActions.get_legal_actions(blind, 2).filter(func(a): return a.action_key == "attack_hydralisk" and a.end_point == [3, 0])
	var ready := PureStateLegalActions.get_legal_actions(blind, 2).filter(func(a): return a.action_key == "reload")
	if blind_shot.is_empty() or ready.is_empty() or Guard.adjust(blind, "zerg", blind_shot, [], base, true).total > Guard.adjust(blind, "zerg", ready, [], base, true).total:
		tests._fail("a stale sighting alone must not reward blind fire over reloading")
		return false
	var shot := firing.filter(func(row): return row.actions[0].action_key == "attack_hydralisk" and row.actions[0].end_point == [3, 0])
	var advance := PureStateLegalActions.get_legal_actions(approach, 1).filter(func(a): return a.action_key == "move_short" and a.end_point == [3, 0])
	var leaf_score := PureStateEvaluator.evaluate_breakdown(approach, "zerg")
	var uncertain := Guard.adjust(approach, "zerg", shot[0].actions, [], leaf_score, true)
	var entry := Guard.adjust(approach, "zerg", shot[0].actions, [{"actions": advance}], leaf_score, true)
	if advance.size() != 1 or uncertain.fog_guard >= entry.fog_guard:
		tests._fail("proximity alone must not trigger the entry bonus")
		return false
	worker.cell = [3, 0]
	var occupied := seat.observe(world, "second", 2, "zerg")
	var hold := Guard.adjust(occupied, "zerg", shot[0].actions, [], leaf_score, true)
	if hold.fog_guard <= entry.fog_guard:
		tests._fail("a visible Command holder must retain priority over a predicted entry")
		return false
	# A diagonal approach has axial distance three even though both
	# coordinate differences are smaller. It can reach home in three moves.
	world.command_hexes = {"zerg": [0, -3], "terran": [0, 3]}
	worker.cell = [2, -2]
	var diagonal := seat.observe(world, "diagonal", 6, "zerg")
	worker.cell = [2, -3]
	var missing := seat.observe(world, "diagonal", 7, "zerg")
	missing.turn_number = 7
	if HexGrid.hex_distance(2, -2, 0, -3) != 3 or not missing.groups[1].units.is_empty():
		tests._fail("invalid diagonal sighting fixture")
		return false
	for observation in [diagonal, missing]:
		var pool := PureStatePlans.get_candidate_plans(observation, "zerg", 2, 2)
		var defense := Guard.revise(observation, "zerg", pool, [])
		var leaf := PureStateEvaluator.evaluate_breakdown(observation, "zerg")
		var adjusted := Guard.adjust(observation, "zerg", defense.back().actions, [], leaf)
		if adjusted.total <= leaf.total:
			tests._fail("expected visible and remembered diagonal threat to reward returning")
			return false
	tests._pass("visible and remembered Command threats guide bounded defense")
	return true
