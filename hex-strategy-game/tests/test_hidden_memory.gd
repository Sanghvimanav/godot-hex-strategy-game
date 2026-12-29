extends RefCounted

const Memory = preload("res://src/simulation/hidden_memory.gd")
const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	var scout := Fixtures._make_unit(1, "res://src/unit/definitions/scout.tres", Vector2i(2, 0))
	var hydra := Fixtures._make_unit(2, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var world := {"hex_radius": 3, "tile_resources": {},
		"groups": [{"name": "zerg", "units": [hydra]}, {"name": "terran", "units": [scout]}]}
	var seat := GameplayAI.new()
	var seen := seat.observe(world, "memory", 1, "zerg")
	seen.turn_number = 1
	if not Memory.advance(seen, {}).is_empty() or not Memory.advance(world, {}).is_empty():
		tests._fail("Only a filtered view with missing enemies may create tracks")
		return false
	scout.cell = [3, 0]
	var fog := seat.observe(world, "memory", 2, "zerg")
	fog.turn_number = 2
	var saved := fog.duplicate(true)
	var tracks := Memory.advance(fog, {})
	scout.cell = [2, 1]
	var same := seat.observe(world, "memory", 2, "zerg")
	same.turn_number = 2
	if tracks != Memory.advance(same, {}) or fog != saved or not tracks.has(1) or tracks[1].cells.size() != 3 \
			or not tracks[1].cells.all(func(c): return c in [Vector2i(3, 0), Vector2i(2, 1), Vector2i(3, -1)]):
		tests._fail("Hidden motion must depend only on prior sighting, movement, map bounds and visible empties")
		return false
	var previous := tracks.duplicate(true)
	hydra.cell = [-1, 0]
	var later := seat.observe(world, "memory", 3, "zerg")
	later.turn_number = 3
	var next := Memory.advance(later, tracks)
	if tracks != previous or next[1].age != 2 or Vector2i(2, 0) not in next[1].cells \
			or Vector2i(3, 0) not in next[1].cells or Vector2i(1, 1) not in next[1].cells:
		tests._fail("A previously visible empty cell can become reachable again, including after holding position")
		return false
	hydra.cell = [1, 0]
	var again := seat.observe(world, "memory", 4, "zerg")
	again.turn_number = 4
	if not Memory.advance(again, next).is_empty():
		tests._fail("Reacquisition must replace every hypothesis")
		return false
	var contradicted := fog.duplicate(true)
	contradicted.groups[0].units[0].cell = [1, 0]
	if not Memory.advance(contradicted, {}).is_empty() or not Memory.advance(later, {}).is_empty():
		tests._fail("Impossible tracks must expire without reappearing from stale sightings")
		return false
	var opening := fog.duplicate(true)
	opening.turn_number = 1
	opening.last_seen = {}
	opening.public_enemies = [{"unit_id": 1, "def_path": scout.def_path},
		{"unit_id": 3, "def_path": scout.def_path, "cell": [3, 0]}]
	var roster := Memory.advance(opening, {})
	if roster[1].cells.size() != 18 or roster[1].unit.has("cell") or roster[1].age != 0 \
			or roster[3].cells != [Vector2i(3, 0)]:
		tests._fail("Public roster may reveal type without a position or current stats")
		return false
	opening.turn_number = 2
	opening.erase("public_enemies")
	var moved := Memory.advance(opening, roster)
	if moved[3].age != 1 or moved[3].cells.size() != 3:
		tests._fail("Deployment knowledge must advance until ordinary observations replace it")
		return false
	# Exercise the actual per-seat boundary, including roster-only starts.
	var settings := {"hidden_memory": true}
	hydra.cell = [0, 0]
	scout.cell = [3, 0]
	var private_view := seat.observe(world, "private", 1, "zerg", settings)
	if not private_view.tracks.is_empty():
		tests._fail("Private deployment cannot seed memory")
		return false
	world.public_enemies = {"zerg": [{"unit_id": 1, "def_path": scout.def_path, "health": 1}]}
	var first := seat.observe(world, "public", 1, "zerg", settings)
	scout.cell = [-3, 0]
	var second := GameplayAI.new().observe(world, "other", 1, "zerg", settings)
	if first != second or first.tracks[1].unit.has("health") or first.tracks[1].unit.has("cell"):
		tests._fail("Roster-only knowledge must not leak private health or position")
		return false
	world.public_enemies.zerg[0].cell = [-3, 0]
	var fixed := seat.observe(world, "known", 1, "zerg", settings)
	world.erase("public_enemies")
	var moved_view := seat.observe(world, "known", 2, "zerg", settings)
	if fixed.tracks[1].cells != [Vector2i(-3, 0)] or moved_view.tracks[1].cells.size() != 3 \
			or not seat.observe(world, "reset", 1, "zerg", settings).tracks.is_empty():
		tests._fail("Public deployment should advance, then reset on a new match")
		return false
	tests._pass("Observation-only hidden movement, coverage, reacquisition and contradictions")
	return true
