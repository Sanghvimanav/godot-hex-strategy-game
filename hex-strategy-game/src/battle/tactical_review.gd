extends RefCounted
## Render the original search evidence only after the session has closed.


static func attach(box: VBoxContainer, history: Array) -> void:
	if history.is_empty():
		return
	var turns := OptionButton.new()
	turns.name = "ReviewTurn"
	box.add_child(turns)
	for row in history:
		turns.add_item("Review turn %d · %s" % [row.turn, row.ai_variant.capitalize()])
	var review := RichTextLabel.new()
	review.name = "DecisionReview"
	review.custom_minimum_size = Vector2(480, 230)
	review.selection_enabled = true
	box.add_child(review)
	turns.item_selected.connect(func(index: int):
		review.text = _describe(history[index])
		review.scroll_to_line(0)
	)
	turns.select(history.size() - 1)
	review.text = _describe(history.back())


static func _orders(actions: Array) -> String:
	var parts := PackedStringArray()
	for order in actions:
		parts.append("#%d %s %s" % [order.unit_id, order.action_key, order.end_point])
	return ", ".join(parts) if not parts.is_empty() else "No orders"


static func _describe(row: Dictionary) -> String:
	var d: Dictionary = row.ai_diagnostics
	var lines := PackedStringArray()
	if row.completed_stage == 0:
		lines.append("Rest fallback · no completed predictions or alternatives")
	elif d.has("learned_proposal"):
		lines.append("Sentinel + proposal SHA-256 " + d.learned_proposal.sha256)
		lines.append("Proposed team · " + _orders(d.learned_proposal.actions))
	else:
		lines.append("Sentinel · " + ArenaPlaytestScenario.POLICY_REVISION.left(7))
	lines.append("AI orders · " + _orders(row.ai_actions))
	lines.append("Your orders · " + _orders(row.human_actions))
	lines.append("Outcome · lost units %s · Command captures %s" % [
		row.execution.died_ids, row.command_hex_capture_completed])
	for group in row.state_after.groups:
		var survivors := PackedStringArray()
		for unit in group.units:
			if unit.health > 0:
				survivors.append("#%d %s %d HP at %s" % [
					unit.unit_id, unit.def_path.get_file().get_basename(), unit.health, unit.cell])
		lines.append("%s · %s" % [group.name.capitalize(), ", ".join(survivors)])
	for plan in d.get("ranked_results", []):
		var kind := "Chosen plan" if plan.actions == row.ai_actions else "Alternative"
		lines.append("\n%s · %s" % [kind, _orders(plan.actions)])
		lines.append("Predicted counter (worst tested) · " + _orders(plan.worst_response_actions))
		lines.append("Root score %.2f · %d/%d replies%s" % [plan.worst_case_score,
			plan.responses_considered, plan.responses_total, " · partial" if plan.pruned else ""])
	return "\n".join(lines)
