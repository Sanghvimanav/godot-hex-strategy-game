extends RefCounted
## Read the frozen report only. Never query the next turn or simulate missing replies.


static func describe(report: Dictionary) -> String:
	var selected: Array = report.orders[report.opponent]
	var lines := PackedStringArray([
		"%s AI   ·   Stage %d   ·   %d simulations" % [
			report.opponent.capitalize(), report.completed_stage, report.simulations],
		"Selected orders   " + _orders(selected),
		"Your orders   " + _orders(report.orders[report.human]),
		"",
		"Actual outcome   ·   " + _result(report.outcome),
	])
	for side in report.after.groups:
		var units := PackedStringArray()
		for unit in side.units:
			units.append("#%d %s at %s · %d HP" % [
				unit.unit_id, unit.def_path.get_file().get_basename().capitalize(),
				_cell(unit.cell), unit.health])
		lines.append("%s in view   %s" % [side.name.capitalize(), "   /   ".join(units) if units else "None"])

	lines.append("")
	var rows: Array = report.diagnostics.get("ranked_results", [])
	if report.fallback != "":
		var reason := "The chosen plan could not be applied." if report.fallback == "live_options" else "No search stage was ready."
		lines.append("Rest fallback   ·   " + reason + " No scores available.")
		return "\n".join(lines)
	if rows.is_empty():
		lines.append("No search evidence recorded. Scores and threats unavailable.")
		return "\n".join(lines)
	var refined: bool = report.diagnostics.has("depth") and report.diagnostics.has("base_actions")
	if refined:
		lines.append("Root scores   ·   Higher scores favor the AI")
		lines.append("Refinement changed the winner." if report.diagnostics.depth.changed else "Refinement kept the root winner.")
	else:
		lines.append("Predictions   ·   Higher scores favor the AI")
	lines.append("Only sampled replies from the AI’s view were tested. Scores are not probabilities.")
	lines.append("The AI favors the best worst-case score. For tied complete plans it compares averages.")
	for row in rows:
		var label := "Chosen" if row.actions == selected else "Alternative"
		if refined and row.actions == report.diagnostics.base_actions and row.actions != selected:
			label = "Root winner"
		lines.append("")
		lines.append("%s   ·   %s" % [label, _orders(row.actions)])
		if not row.has_all(["responses_considered", "responses_total", "worst_case_score"]):
			lines.append("Incomplete   ·   Scores unavailable")
		elif row.get("pruned", false):
			lines.append("Pruned   ·   %d/%d replies   ·   Worst so far %.2f   ·   Average unavailable" % [
				row.responses_considered, row.responses_total, row.worst_case_score])
		elif row.get("average_complete", false) and row.has("average_score") and row.responses_considered == row.responses_total:
			lines.append("Complete   ·   %d/%d replies   ·   Worst %.2f   ·   Average %.2f" % [
				row.responses_considered, row.responses_total, row.worst_case_score, row.average_score])
		else:
			lines.append("Incomplete   ·   Scores unavailable")
		lines.append("Worst reply tested   " + _orders(row.get("worst_response_actions", [])))
	return "\n".join(lines)


static func _result(outcome: Dictionary) -> String:
	if outcome.is_empty():
		return "Match continues"
	return "Draw" if outcome.winner == "" else outcome.winner.capitalize() + " won"


static func _orders(actions: Array) -> String:
	var items := PackedStringArray()
	for order in actions:
		var label := "#%d " % order.unit_id
		if order.action_key in UnitDefinition.REST_ACTION_KEYS:
			label += "Rest"
		else:
			label += order.action_key.capitalize() + " → " + _cell(order.end_point)
		items.append(label)
	return "   /   ".join(items) if items else "None recorded"


static func _cell(cell: Array) -> String:
	return "(%d, %d)" % cell
