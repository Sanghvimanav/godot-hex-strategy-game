extends RefCounted
## Older recordings contain movement and automatic checks, not confirmed hits.
## Project recorded paths through sight, then reconcile with the supplied snapshot.


static func prepare(record: Dictionary, before: Dictionary, after: Dictionary, observer: String, turn: int) -> Dictionary:
	if not before.has("groups") or not after.has("groups"):
		return {}
	var result := TurnResult.new()
	result.starting_state = PlayerTurnView.snapshot(before, observer)
	result.final_state = PlayerTurnView.snapshot(after, observer)
	if result.starting_state.is_empty() or result.final_state.is_empty():
		return {}
	result.resolved_turn = turn
	result.match_id = after.get("game_id", "legacy")
	result.instance_id = after.get("instance_id", "legacy")
	result.outcome = {"status": after.get("phase", "playing")}
	if result.outcome.status == "planning":
		result.outcome.status = "playing"
	var timings := {}
	for order in record.get("summary", []):
		if not order is Dictionary or order.get("cancelled", false):
			continue
		var timing = order.get("action_type")
		if timing in TurnExecutionCore.MOVE_TYPES:
			var id := int(order.get("unit_id", -1))
			timings[id] = timing if timings.get(id, timing) == timing else ""

	var moves := {}
	for action in record.get("actions", []):
		if not action is Dictionary or action.get("type") != "move":
			continue
		var id := int(action.get("unit_id", -1))
		var timing = action.get("movement_phase", timings.get(id, "move"))
		var path = action.get("path")
		if timing not in TurnExecutionCore.MOVE_TYPES or not path is Array or path.size() < 2:
			continue
		if path.all(func(cell): return cell is Array and cell.size() == 2):
			moves[id] = {"timing": timing, "path": path.duplicate(true)}

	var actors := result.starting_state.duplicate(true)
	for phase in Actions.ACTION_ORDER:
		result.begin_phase(phase)
		for group in actors.groups:
			for unit in group.units:
				var move: Dictionary = moves.get(unit.unit_id, {})
				if move.get("timing") != phase:
					continue
				var origin: Array = unit.cell
				var path: Array = move.path
				if path.front() != origin:
					path.push_front(origin)
				unit.cell = path.back()
				result.record_move({"unit": unit, "group": group, "action": {"action_key": phase}}, origin, path)
	result.begin_phase("end of turn")
	var view := PlayerTurnView.prepare(result, observer)
	var hp := {}
	for group in view.starting_state.groups:
		if group.name == observer:
			for unit in group.units:
				hp[unit.unit_id] = unit.health
	var changes := {}
	for group in view.final_state.groups:
		if group.name == observer:
			for unit in group.units:
				if hp.has(unit.unit_id) and hp[unit.unit_id] != unit.health:
					changes[unit.unit_id] = {"before": hp[unit.unit_id], "after": unit.health}
	view.phases.back().legacy_hp = changes
	return view
