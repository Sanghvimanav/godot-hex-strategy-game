extends RefCounted
## Tactical prior only. No hypothetical unit is added to a view or a simulation.
const Escape = preload("res://src/simulation/safe_exit.gd")
const HIT_COST := 30.0
const LETHAL_COST := 200.0


## Build once per observation. Each origin gets one vote, even if several
## orders hit the same hex. Coverage fractions are not hit probabilities.
static func prepare(view: Dictionary, side: String, tracks: Dictionary) -> Dictionary:
	var risks := {}
	if view.get("observer_group") != side:
		return risks
	for id in tracks:
		var track: Dictionary = tracks[id]
		if track.cells.is_empty() or not TurnExecutionCore.find_unit_by_id(view, id).is_empty():
			continue
		var definition := TurnExecutionCore.get_unit_def(track.unit.def_path)
		var origins := []
		for cell in track.cells:
			var coverage := _coverage(view, id, definition, cell)
			if not coverage.is_empty():
				origins.append(coverage)
		if not origins.is_empty():
			# Stale sightings may include enemies that no longer exist.
			risks[id] = {"origins": origins, "weight": minf(1.0, 2.0 / maxi(1, track.age)) / track.cells.size()}
	return risks


## Reach is an upper bound based on unit capabilities. Do not assume that
## old energy or status values still apply. Keep attack phases separate.
static func _coverage(view: Dictionary, id: int, definition: Dictionary, cell: Vector2i) -> Dictionary:
	var actor := {"unit_id": id, "cell": [cell.x, cell.y]}
	var phases := {}
	for key in definition.ability_action_keys:
		var config := Actions.get_action_config(key)
		if config.get("damage", 0) <= 0:
			continue
		var phase := Actions.resolution_phase_index_for_action_key(key)
		for order in PureStateLegalActions._candidate_actions_for_key(actor, key):
			if not PureStateLegalActions._candidate_within_board(view, order):
				continue
			for raw in PureStatePlans._damage_cells_for_action(cell, order, config):
				_mark(phases, phase, PureStatePlans._cell_from_variant(raw, cell), config.damage)
	for key in definition.passive_action_keys:
		var config := Actions.get_action_config(key)
		if config.get("pattern") != "self" or config.get("damage", 0) <= 0:
			continue
		var phase := Actions.resolution_phase_index_for_action_key(key)
		_mark(phases, phase, cell, config.damage)
		for move in definition.move_action_keys:
			if Actions.get_action_type(move) not in TurnExecutionCore.MOVE_TYPES \
					or Actions.resolution_phase_index_for_action_key(move) >= phase:
				continue
			for order in PureStateLegalActions._candidate_actions_for_key(actor, move):
				if PureStateLegalActions._candidate_within_board(view, order):
					_mark(phases, phase, Escape._cell(order.end_point), config.damage)
	return phases


static func _mark(phases: Dictionary, phase: int, target: Vector2i, damage: int) -> void:
	if not phases.has(phase):
		phases[phase] = {}
	phases[phase][target] = maxi(damage, phases[phase].get(target, 0))


## A single hidden shooter cannot choose separate shots for every ally.
## Charge only its most costly opportunity per origin. Terminal results
## take precedence in the caller.
static func adjustment(view: Dictionary, side: String, actions: Array, data: Dictionary) -> float:
	if data.is_empty() or view.get("observer_group") != side:
		return 0.0
	var goal := PureStatePlans._enemy_command_hex(view, side)
	var targets := []
	for order in actions:
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(view, order.unit_id).unit
		var landing := Escape._landing(unit, order)
		if goal.get("cell") == landing:
			continue
		var move_phase := Actions.resolution_phase_index_for_action_key(order.action_key)
		targets.append({"start": Escape._cell(unit.cell), "end": landing, "phase": move_phase, "hp": unit.health})
	var cost := 0.0
	for risk in data.values():
		for origin in risk.origins:
			var worst := 0.0
			for phase in origin:
				for target in targets:
					var cell: Vector2i = target.start if phase < target.phase else target.end
					var damage: int = origin[phase].get(cell, 0)
					worst = maxf(worst, LETHAL_COST if damage >= target.hp else HIT_COST * damage)
			cost += worst * risk.weight
	return -cost


## A staging plan fixes the runner and escort. Protect its other movers
## before pruning, or every candidate can send the same ally into fire.
static func protect_companions(view: Dictionary, side: String, plan: Dictionary,
		danger: Dictionary, data: Dictionary) -> void:
	if data.is_empty():
		return
	var occupied := danger.duplicate()
	for order in plan.actions:
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(view, order.unit_id).unit
		occupied[Escape._landing(unit, order)] = true
	for i in plan.actions.size():
		var old: Dictionary = plan.actions[i]
		if old.unit_id in [plan.runner, plan.escort] or not Escape._moves(old):
			continue
		var unit: Dictionary = TurnExecutionCore.find_unit_by_id(view, old.unit_id).unit
		var exposure := adjustment(view, side, [old], data)
		if exposure >= -HIT_COST:
			continue
		var best := old
		var initial := Escape._score(view, side, unit, old)
		var value := initial + exposure
		for move in PureStateLegalActions.get_legal_actions(view, old.unit_id):
			if not Escape._moves(move) or occupied.has(Escape._landing(unit, move)):
				continue
			var cost := adjustment(view, side, [move], data)
			var score := Escape._score(view, side, unit, move) + cost
			if cost > exposure and score > value:
				value = score
				best = move
		if best != old:
			occupied[Escape._landing(unit, best)] = true
			plan.actions[i] = best
			plan.proposal_score += Escape._score(view, side, unit, best) - initial
			plan.objective_progress += PureStatePlans._objective_progress_for_action(view, side, unit, best) \
					- PureStatePlans._objective_progress_for_action(view, side, unit, old)
			plan.intent = PureStatePlanIntents.classify_plan(view, side, plan.actions)
