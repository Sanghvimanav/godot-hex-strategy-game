extends RefCounted
## When a visible defender has a free shot, offer a joint regroup order.
## Only spend a slot if an ally can actually reach firing/contact range.
const Escape = preload("res://src/simulation/safe_exit.gd")
const Trade = preload("res://src/simulation/tactical_trade.gd")
const Footprint = preload("res://src/simulation/damage_footprint.gd")
const Lead = preload("res://src/simulation/lead_shot.gd")
# One objective step of credit. Risk is capped at the trade evaluator's
# single-exchange limit. These are development weights, not game rules.
const PREPARE := 48.0


static func propose(state: Dictionary, side: String, other: String, rows: Array, hidden_fire: Dictionary = {}) -> Dictionary:
	if state.get("observer_group") != side or rows.size() < 3:
		return {}
	var goal := PureStatePlans._enemy_command_hex(state, side)
	var allies: Array = PureStatePlans._find_group(state, side).units
	if goal.is_empty() or allies.size() < 2 or not state.command_hexes.has(side):
		return {}
	for unit in allies:
		if Escape._cell(unit.cell) == goal.cell:
			return {}
	var danger := {}
	var guns := {}
	var home := Escape._cell(state.command_hexes[side])
	for enemy in PureStatePlans._find_group(state, other).units:
		var cell := Escape._cell(enemy.cell)
		if HexGrid.hex_distance(home.x, home.y, cell.x, cell.y) <= 1:
			return {}
		var legal := PureStateLegalActions.get_legal_actions(state, enemy.unit_id)
		var fire := Footprint.estimate(state, legal.filter(Lead._normal_shot))
		if not fire.is_empty():
			guns[enemy.unit_id] = {"fire": fire, "cell": cell}
		danger.merge(Trade._coverage(state, enemy))
	if guns.is_empty():
		return {}

	var cover := {}
	var units := {}
	for unit in allies:
		units[unit.unit_id] = unit
		cover.merge(Trade._coverage(state, unit))
	var lead: Dictionary = rows.front()
	for order in lead.actions:
		var runner: Dictionary = units[order.unit_id]
		if PureStatePlans._objective_progress_for_action(state, side, runner, order) <= 0:
			continue
		var target := Escape._cell(order.end_point)
		if target == goal.cell:
			continue
		for shooter in guns:
			var gun: Vector2i = guns[shooter].cell
			if target == gun or not guns[shooter].fire.has(target) or cover.has(gun):
				continue
			var regroup := {}
			var reach := {}
			for source in rows:
				var plan := _pair(state, side, units, source, runner, gun, danger, reach)
				if plan.is_empty():
					continue
				if regroup.is_empty() or plan.steps < regroup.steps \
						or (plan.steps == regroup.steps and plan.proposal_score > regroup.proposal_score):
					regroup = plan
			if not regroup.is_empty() and not hidden_fire.is_empty():
				preload("res://src/simulation/hidden_fire.gd").protect_companions(state, side, regroup, danger, hidden_fire)
			if regroup.is_empty() or rows.any(func(row): return row.actions == regroup.actions):
				continue
			# Preserve the incumbent and at least one immediate advance.
			for slot in range(1, rows.size()):
				if slot == rows.size() - 2 or rows[slot].get("counter_conditioned", false):
					continue
				regroup.slot = slot
				regroup.shooter = shooter
				regroup.exposed = []
				for action in PureStateLegalActions.get_legal_actions(state, runner.unit_id):
					if action.end_point != state.command_hexes[other] and guns[shooter].fire.has(Escape._cell(action.end_point)) \
							and PureStatePlans._objective_progress_for_action(state, side, runner, action) > 0:
						regroup.exposed.append(action.end_point)
				return regroup
	return {}


static func _pair(state: Dictionary, side: String, units: Dictionary, lead: Dictionary,
		runner: Dictionary, gun: Vector2i, danger: Dictionary, reach: Dictionary) -> Dictionary:
	var waits := []
	for move in PureStateLegalActions.get_legal_actions(state, runner.unit_id):
		if not Escape._moves(move) and move.action_key not in PureStatePlans.REST_ACTION_KEYS:
			continue
		var progress := PureStatePlans._objective_progress_for_action(state, side, runner, move)
		if progress == 0 and not danger.has(Escape._landing(runner, move)):
			waits.append(move)
	if waits.is_empty():
		return {}

	var best := {}
	var projected := state.duplicate(true)
	for order in lead.actions:
		var ally: Dictionary = units[order.unit_id]
		if ally.unit_id == runner.unit_id or ally.cell in state.command_hexes.values():
			continue
		var actor: Dictionary = TurnExecutionCore.find_unit_by_id(projected, ally.unit_id).unit
		for move in PureStateLegalActions.get_legal_actions(state, ally.unit_id):
			if not Escape._moves(move) or danger.has(Escape._cell(move.end_point)):
				continue
			var wait := {}
			for option in waits:
				if Escape._landing(runner, option) != Escape._cell(move.end_point):
					wait = option
					break
			if wait.is_empty():
				continue
			var key := Vector3i(ally.unit_id, move.end_point[0], move.end_point[1])
			if not reach.has(key):
				reach[key] = _to_range(projected, actor, move, gun)
			var steps: int = reach[key]
			if steps == 0 or steps >= best.get("steps", 3):
				continue
			var actions := []
			var score := float(lead.proposal_score)
			var progress := 0
			for old in lead.actions:
				var unit: Dictionary = units[old.unit_id]
				var action: Dictionary = old
				if unit.unit_id == runner.unit_id:
					action = wait
				elif unit.unit_id == ally.unit_id:
					action = move
				actions.append(action)
				progress += PureStatePlans._objective_progress_for_action(state, side, unit, action)
				score += Escape._score(state, side, unit, action) - Escape._score(state, side, unit, old)
			var occupied := {}
			var unsafe := false
			for action in actions:
				var cell := Escape._landing(units[action.unit_id], action)
				if occupied.has(cell) or danger.has(cell):
					unsafe = true
					break
				occupied[cell] = true
			if unsafe:
				continue
			best = {"actions": actions, "proposal_score": score, "objective_progress": progress,
					"intent": PureStatePlanIntents.classify_plan(state, side, actions), "steps": steps,
					"runner": runner.unit_id, "escort": ally.unit_id, "defender": [gun.x, gun.y]}
	return best


## Forecast geometry only, with the current observation and legal orders.
## A two-step approach is allowed only when one step cannot provide cover.
static func _to_range(view: Dictionary, actor: Dictionary, move: Dictionary, gun: Vector2i) -> int:
	var origin: Array = actor.cell
	actor.cell = move.end_point
	var steps := 0
	if Trade._coverage(view, actor).has(gun):
		steps = 1
	elif HexGrid.hex_distance(origin[0], origin[1], gun.x, gun.y) > HexGrid.hex_distance(
			actor.cell[0], actor.cell[1], gun.x, gun.y):
		for follow in PureStateLegalActions.get_legal_actions(view, actor.unit_id):
			if not Escape._moves(follow):
				continue
			actor.cell = follow.end_point
			if Trade._coverage(view, actor).has(gun):
				steps = 2
				break
	actor.cell = origin
	return steps


## Compare progress towards support against a free shot at the same
## advancing unit. Terminal outcomes and actual exchanges take precedence.
static func adjustment(state: Dictionary, after: Dictionary, orders: Array, proposal: Dictionary) -> float:
	if proposal.is_empty() or not after.get("turn_outcome", {}).is_empty():
		return 0.0
	var runner := TurnExecutionCore.find_unit_by_id(after, proposal.runner)
	var escort := TurnExecutionCore.find_unit_by_id(after, proposal.escort)
	if runner.is_empty() or escort.is_empty():
		return 0.0
	if orders == proposal.actions:
		return PREPARE
	if runner.unit.cell not in proposal.exposed:
		return 0.0
	# Do not penalize a productive exchange or a capture.
	for group in state.groups:
		if group.name == runner.group.name:
			continue
		for enemy in group.units:
			var survivor := TurnExecutionCore.find_unit_by_id(after, enemy.unit_id)
			if survivor.is_empty() or survivor.unit.health < enemy.health:
				return 0.0
	return -Trade.MAX_ADJUSTMENT
