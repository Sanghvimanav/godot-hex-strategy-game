extends RefCounted
## Rebuild from the visible prefix so seeking backwards cannot retain later facts.


static func show(view: Dictionary, index: int, active := false, checkpoint := false) -> void:
	var names := {}
	for side in view.starting_state.groups:
		for unit in side.units:
			_register(names, unit)
	var lines := []
	for i in range(index + 1):
		var phase: Dictionary = view.phases[i]
		if not observable(phase):
			continue
		for transition in phase.transitions:
			_register(names, transition.unit)
		for change in phase.unit_changes.values():
			if change.created:
				_register(names, change.after)
		var current := active and i == index
		lines.append(("▶ " if current or (checkpoint and i == index) else "") + str(phase.name).capitalize())
		for action in phase.actions:
			var passive := "triggered " if action.passive else ""
			var reason := ""
			if not current and action.has("reason"):
				reason = " · " + str(action.reason).replace("_", " ")
			var title := _action_name(action.action_key)
			lines.append("  %s · %s%s%s" % [names[action.actor_id], passive, title, reason])
		if not current:
			_outcomes(lines, names, phase)
	var title := "Turn %d actions" % view.resolved_turn
	if checkpoint and index >= 0 and not observable(view.phases[index]):
		title += "   ▶ " + str(view.phases[index].name).capitalize()
	if lines.is_empty() and not checkpoint:
		lines.append("No visible actions")
	EventBus.show_replay_summary.emit(lines, title)


static func _action_name(key: String) -> String:
	return Actions.get_action_config(key).get("name", key.capitalize())


static func _register(names: Dictionary, unit: Dictionary) -> void:
	var path: String = unit.get("def_path", "")
	var definition := load(path) as UnitDefinition if not path.is_empty() else null
	names[unit.unit_id] = "%s #%d" % [definition.name if definition else "Unit", unit.unit_id]


static func observable(phase: Dictionary) -> bool:
	for key in ["actions", "hits", "effects", "transitions", "cancellations", "unit_changes", "group_changes", "tile_changes"]:
		if not phase[key].is_empty():
			return true
	return not phase.get("legacy_hp", {}).is_empty()


static func _outcomes(lines: Array, names: Dictionary, phase: Dictionary) -> void:
	for transition in phase.transitions:
		var movement := "came into sight" if transition.event == "appear" else "left sight"
		lines.append("  %s %s" % [names[transition.unit_id], movement])
	for id in phase.get("legacy_hp", {}):
		var hp: Dictionary = phase.legacy_hp[id]
		lines.append("  %s · %d HP → %d" % [names[id], hp.before, hp.after])
	for order in phase.cancellations:
		var reason := str(order.reason).replace("_", " ")
		if order.reason == "eliminated_before_phase" and not order.cause_phase.is_empty():
			reason = "eliminated in " + str(order.cause_phase).capitalize()
		lines.append("  %s · %s cancelled · %s" % [names[order.actor_id], _action_name(order.action_key), reason])
	for hit in phase.hits:
		var source: String = names.get(hit.get("source_id"), "an unseen source")
		if hit.has("effect_id"):
			source = phase.effects[hit.effect_id].kind
		var verb := "received" if hit.kind == "heal" else "took"
		var kind := "healing" if hit.kind == "heal" else str(hit.kind).replace("_", "-")
		lines.append("  %s %s %d %s from %s" % [names[hit.target_id], verb, hit.amount, kind, source])
	for id in phase.totals:
		var total: Dictionary = phase.totals[id]
		var change: Dictionary = phase.unit_changes[id]
		var amounts := []
		if total.damage:
			amounts.append("%d damage" % total.damage)
		if total.healing:
			amounts.append("%d healing" % total.healing)
		var hp := ""
		if not change.disappeared:
			hp = "%d HP → %d " % [change.before.health, change.after.health]
		lines.append("  %s · %s(%s)" % [names[id], hp, ", ".join(amounts)])
	for id in phase.unit_changes:
		var change: Dictionary = phase.unit_changes[id]
		if change.removed and not change.disappeared:
			lines.append("  %s eliminated" % names[id])
