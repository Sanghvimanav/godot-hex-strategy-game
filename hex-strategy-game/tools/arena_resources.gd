extends RefCounted
## Retain the returned references for the duration of the measurement.
static func unit_definitions() -> Array:
	var definitions := []
	for file in DirAccess.get_files_at("res://src/unit/definitions"):
		if file.ends_with(".tres"):
			definitions.append(load("res://src/unit/definitions/" + file))
	return definitions
