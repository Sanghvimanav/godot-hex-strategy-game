extends RefCounted
## B appends normalized tactical features to A in a fixed order.
const FORMAT := "tactical_enhanced_v1"
const GROUPS := {
	"distances": preload("res://src/battle/ai/spatial_distances.gd"),
	"coverage": preload("res://src/battle/ai/spatial_coverage.gd"),
	"timing": preload("res://src/battle/ai/spatial_timing.gd"),
}
const BASE := [
	"move", "fast", "max_range", "damage", "energy_consumption", "stun_duration",
	"recharge", "move_health_div4", "move_energy_div4", "move_sight_div4",
	"move_goal_progress", "move_home_progress", "at_goal", "at_home",
	"enemy_on_target", "enemy_adjacent_nearest", "same_target", "adjacent_target",
	"movement_overlap",
]
const DIVISOR := 4.0
var encoding_usec := 0


static func compatible(model: Dictionary, descriptor: Dictionary) -> bool:
	var settings = model.get("settings")
	if not settings is Dictionary or settings.size() != 2 or settings.get("tactical_divisor") != DIVISOR:
		return false
	var flags = settings.get("groups")
	if not flags is Dictionary or flags.size() != GROUPS.size():
		return false
	var names := BASE.duplicate()
	for group in GROUPS:
		if not flags.get(group) is bool:
			return false
		if flags[group]:
			names.append_array(GROUPS[group].NAMES)
	var corpus = model.get("corpus_sha256")
	var dataset = model.datasets[model.source_id]
	return corpus is String and corpus.length() == 64 and corpus.is_valid_hex_number(false) \
		and descriptor.get("corpus_sha256", corpus) == corpus and dataset is Dictionary \
		and dataset.get("corpus_sha256") == corpus and dataset.get("split") == "train" \
		and names.size() > BASE.size() and model.get("feature_order") == names \
		and model.get("parameter_count") == names.size() and model.weights.size() == names.size() \
		and model.get("decoder_sweeps") == 2


func append_features(values: Array, flags: Dictionary, view: Dictionary, inputs: Dictionary, order: Dictionary, team: Dictionary) -> void:
	var start := Time.get_ticks_usec()
	for group in GROUPS:
		if flags[group]:
			for value in GROUPS[group].features(view, inputs, order, team):
				values.append(value / DIVISOR)
	encoding_usec += Time.get_ticks_usec() - start
