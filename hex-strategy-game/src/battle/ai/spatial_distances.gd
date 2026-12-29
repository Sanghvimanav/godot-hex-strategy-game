extends RefCounted
## B1. Raw hex distances from a GameplayAI observation. No resolution or fog guesses.
const NAMES := [
	"before_home", "before_goal", "before_defender", "before_teammate",
	"after_home", "after_goal", "after_defender", "after_teammate",
	"target_home", "target_goal", "target_defender", "target_teammate",
]


static func landing(cell: Array, order: Dictionary) -> Array:
	return order.end_point if order and order.path else cell


## Before uses current teammates. After and target use intended landings.
## Defenders remain at observed positions. The decoder keys team choices by unit ID.
static func features(view: Dictionary, _inputs: Dictionary, order: Dictionary, team: Dictionary) -> Array:
	var side: String = view.observer_group
	var index := int(view.groups[0].name != side)
	var enemy: Dictionary = view.groups[1-index]
	var actor: Array
	var current := []
	var future := []
	for unit in view.groups[index].units:
		if unit.unit_id == order.unit_id:
			actor = unit.cell
		else:
			current.append(unit.cell)
			future.append(landing(unit.cell, team.get(unit.unit_id, {})))
	var defenders := []
	for unit in enemy.units:
		defenders.append(unit.cell)
	var home: Array = view.command_hexes[side]
	var goal: Array = view.command_hexes[enemy.name]
	var values := _at(actor, home, goal, defenders, current)
	values.append_array(_at(landing(actor, order), home, goal, defenders, future))
	values.append_array(_at(order.end_point, home, goal, defenders, future))
	return values


static func _at(cell: Array, home: Array, goal: Array, defenders: Array, allies: Array) -> Array:
	return [_distance(cell, home), _distance(cell, goal), _nearest(cell, defenders), _nearest(cell, allies)]


static func _nearest(cell: Array, others: Array) -> int:
	var nearest := -1
	for other in others:
		var span := _distance(cell, other)
		if nearest == -1 or span < nearest:
			nearest = span
	return nearest


static func _distance(a: Array, b: Array) -> int:
	return HexGrid.hex_distance(a[0], a[1], b[0], b[1])
