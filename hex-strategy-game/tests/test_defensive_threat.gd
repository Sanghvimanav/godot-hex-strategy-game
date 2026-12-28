extends RefCounted

const Threat = preload("res://src/simulation/defensive_threat.gd")
const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	return _check(tests, "marine", [[1, 0], [1, -1]]) and _check(tests, "scout", [[2, 0]])


static func _check(tests: Node, shooter: String, destinations: Array) -> bool:
	var gun := Fixtures._make_unit(1, "res://src/unit/definitions/%s.tres" % shooter, Vector2i.ZERO)
	var mover := Fixtures._make_unit(2, "res://src/unit/definitions/zergling.tres", Vector2i(2, -1))
	var state := {
		"observer_group": "zerg", "hex_radius": 3, "tile_resources": {},
		"groups": [{"name": "terran", "units": [gun]}, {"name": "zerg", "units": [mover]}],
	}
	var legal := PureStateLegalActions.get_legal_actions(state, 1)
	var replies := []
	for action in legal:
		if action.action_key in ["attack_short", "attack_ray"] and action.end_point[0] < 0:
			replies.append({"actions": [action], "intent": "commit", "proposal_score": 0.0})
	var own := []
	for action in PureStateLegalActions.get_legal_actions(state, 2):
		if action.action_key == "fast_move" and action.end_point in destinations:
			own.append({"actions": [action]})
	if own.size() != destinations.size() or replies.size() < 2:
		tests._fail("missing legal movement or attack fixtures")
		return false

	var snapshot := [state, own, replies].duplicate(true)
	var revised := Threat.revise(state, "zerg", own, replies)
	var shot: Dictionary = revised.back().actions[0]
	if revised.size() != replies.size() or revised.slice(0, -1) != replies.slice(0, -1) \
			or shot not in legal or shot.end_point != destinations[0]:
		tests._fail("expected legal " + shooter + " shot covering all exposed landings")
		return false
	if snapshot != [state, own, replies] or Threat.revise(state, "zerg", own, replies) != revised \
			or Threat.revise(state, "zerg", own, revised) != revised:
		tests._fail("threat revision mutated inputs, varied, or repeated covered fire")
		return false
	if shooter == "marine":
		state.command_hexes = {"zerg": [3, -1], "terran": [-3, 1]}
		mover.health = 1
		var advances := []
		for order in legal:
			if PureStatePlans._objective_progress_for_action(state, "terran", gun, order) > 0:
				advances.append({"actions": [order], "intent": "commit", "objective_progress": 1,
					"proposal_score": PureStatePlans._score_action(state, "terran", gun, order)
						+ PureStatePlans.OBJECTIVE_PROGRESS_PROPOSAL_WEIGHT})
		var defense := Threat.revise(state, "zerg", own, advances)
		if advances.size() != 2 or defense.front() != advances.front() or defense.back().actions != [shot] \
				or defense.back().objective_progress != 0 or not is_equal_approx(
					defense.back().proposal_score, PureStatePlans._score_action(state, "terran", gun, shot)
				):
			tests._fail("expected a lethal Marine shot while retaining the strongest advance")
			return false
		var sole := [replies.front(), advances.back()]
		if Threat.revise(state, "zerg", own, sole) != sole:
			tests._fail("lost the only objective advance")
			return false
		if not _companion(tests, state.duplicate(true), own.duplicate(true), advances.duplicate(true), shot):
			return false
	if shooter == "scout":
		# The retained Scout alone cannot kill. A second legal ray can.
		mover.health = 2
		var companion := Fixtures._make_unit(3, gun.def_path, Vector2i(1, 0))
		state.groups[0].units.append(companion)
		var ray: Dictionary = PureStateLegalActions.get_legal_actions(state, 3).filter(
			func(a): return a.action_key == "attack_ray" and a.end_point == [2, 0]
		)[0]
		for reply in replies:
			reply.actions.append(ray)
		var rest: Dictionary = legal.filter(func(a): return a.action_key == "rest_no_energy")[0]
		var single: Array = snapshot[2].slice(0, 1)
		single.append({"actions": [rest], "intent": "hold", "proposal_score": 0.0})
		var lone := state.duplicate(true)
		lone.groups[0].units.pop_back()
		if Threat.revise(lone, "zerg", own, single) != single:
			tests._fail("retain unique wait for a nonlethal target")
			return false
		lone.groups[1].units[0].health = 1
		if Threat.revise(lone, "zerg", own, single).back().actions != [shot]:
			tests._fail("a lone shooter can fire instead of waiting on a lethal opportunity")
			return false
		replies.back().actions[0] = rest
		var focused := Threat.revise(state, "zerg", own, replies)
		if focused.back().actions != [shot, ray]:
			tests._fail("expected a lethal volley preserving the companion ray")
			return false
		mover.health = 1
		if Threat.revise(state, "zerg", own, replies) != replies:
			tests._fail("already lethal coverage should not invite overkill")
			return false
		mover.health = 2
	state.erase("observer_group")
	if Threat.revise(state, "zerg", own, replies) != replies:
		tests._fail("threat prediction requires the planning seat observation")
		return false
	return true


static func _companion(tests: Node, state: Dictionary, own: Array, replies: Array, shot: Dictionary) -> bool:
	const Escape = preload("res://src/simulation/safe_exit.gd")
	var worker := Fixtures._make_unit(3, "res://src/unit/definitions/excavator.tres", Vector2i(-2, 0))
	var hydra := Fixtures._make_unit(4, "res://src/unit/definitions/hydralisk.tres", Vector2i(-3, 0))
	worker.health = 1
	state.groups[0].units.append(worker)
	state.groups[1].units.append(hydra)
	var legal := PureStateLegalActions.get_legal_actions(state, 3)
	var exposed: Dictionary = legal.filter(func(a): return a.action_key == "move_short" and a.end_point == [-1, 0])[0]
	var fire: Dictionary = PureStateLegalActions.get_legal_actions(state, 4).filter(
		func(a): return a.action_key == "attack_hydralisk" and a.end_point == [-1, 0]
	)[0]
	for row in own:
		row.actions.append(fire)
	var gun: Dictionary = state.groups[0].units[0]
	for reply in replies:
		reply.actions.append(exposed)
		reply.objective_progress += 1
		reply.proposal_score = Escape._score(state, "terran", gun, reply.actions[0]) + Escape._score(state, "terran", worker, exposed)
	var saved := replies.duplicate(true)
	var revised := Threat.revise(state, "zerg", own, replies)
	var plan: Dictionary = revised.back()
	var move: Dictionary = plan.actions[1]
	var expected := Escape._score(state, "terran", gun, shot) + Escape._score(state, "terran", worker, move)
	if replies != saved or revised.front() != replies.front() or plan.actions[0] != shot or move not in legal \
			or move.action_key != "move_short" or move.end_point == exposed.end_point or not is_equal_approx(expected, plan.proposal_score) \
			or plan.objective_progress != PureStatePlans._objective_progress_for_action(state, "terran", worker, move):
		tests._fail("a predictive attack should avoid sacrificing its companion to projected fire")
		return false
	# A shot already in the beam need not cost a stationary companion.
	worker.cell = [-1, 0]
	worker.energy = 2
	var supply := preload("res://tests/test_safe_exit.gd")._order(state, 3, "resupply_adjacent", [-1, 0])
	var existing := revised.duplicate(true)
	existing.back().actions[1] = supply
	existing.back().objective_progress = 0
	var covered := Threat.revise(state, "zerg", own, existing)
	if supply.is_empty() or covered.back().actions[0] != shot or covered.back().actions[1].action_key != "move_short" \
			or existing.back().actions[1] != supply:
		tests._fail("preserve the shot and move the stationary companion out of lethal fire")
		return false
	worker.cell = [-2, 0]
	worker.health = 2
	if Threat.revise(state, "zerg", own, replies).back().actions[1] != exposed:
		tests._fail("do not sum mutually exclusive shots to infer a lethal trade")
		return false
	return true
