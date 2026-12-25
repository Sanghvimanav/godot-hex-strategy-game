extends RefCounted

const BUDGETS := [100, 500, 2000, 5000]
const LABELS := ["Easy · 100 ms", "Normal · 500 ms", "Hard · 2 s", "Expert · 5 s"]
const PREVIEW_LABEL := "Selective preview (experimental)"


static func populate_budget(option: OptionButton) -> void:
	for index in BUDGETS.size():
		option.add_item(LABELS[index], BUDGETS[index])
	option.select(1)


static func settings(preview: bool) -> Dictionary:
	var result := PureStateArenaSuite.agent_settings("balanced")
	result.selective_depth = preview
	return result
