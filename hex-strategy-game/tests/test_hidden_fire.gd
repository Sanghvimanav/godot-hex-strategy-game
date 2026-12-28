extends RefCounted

const Fire = preload("res://src/simulation/hidden_fire.gd")
const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")


static func run_all(tests: Node) -> bool:
	var ally := Fixtures._make_unit(1, "res://src/unit/definitions/zergling.tres", Vector2i.ZERO)
	ally.health = 1
	var enemy := Fixtures._make_unit(2, "res://src/unit/definitions/scout.tres", Vector2i(3, 0))
	var world := {"groups": [{"name": "a", "units": [ally]}, {"name": "b", "units": [enemy]}],
			"hex_radius": 4, "tile_resources": {}}
	var view := GameplayAI.new().observe(world, "test", 4, "a")
	var before := view.duplicate(true)
	var tracks := {2: {"unit": enemy, "age": 2, "cells": [Vector2i(3, 0), Vector2i(2, 1),
			Vector2i(1, 2), Vector2i(0, 3), Vector2i(-1, 3)]}}
	var exposed := [{"unit_id": 1, "action_key": "fast_move", "end_point": [1, 0]}]
	var safe := [{"unit_id": 1, "action_key": "fast_move", "end_point": [-1, 0]}]
	var data := Fire.prepare(view, "a", tracks)
	if not is_equal_approx(Fire.adjustment(view, "a", exposed, data), -0.6 * Fire.LETHAL_COST) \
			or Fire.adjustment(view, "a", safe, data) != 0 or view != before \
			or not Fire.prepare(world, "a", tracks).is_empty():
		tests._fail("expected three of five origins to threaten the advance without modifying the observation")
		return false
	view.command_hexes = {"b": [1, 0]}
	if Fire.adjustment(view, "a", exposed, data) != 0:
		tests._fail("preserve command pressure")
		return false
	view.erase("command_hexes")
	tracks[2].unit = Fixtures._make_unit(2, "res://src/unit/definitions/zergling.tres", Vector2i(2, 0))
	tracks[2].cells = [Vector2i(2, 0)]
	data = Fire.prepare(view, "a", tracks)
	var late := [{"unit_id": 1, "action_key": "move_short", "end_point": [1, 0]}]
	if Fire.adjustment(view, "a", exposed, data) >= 0 or Fire.adjustment(view, "a", late, data) != 0:
		tests._fail("fast passive can strike only the fast mover at its destination")
		return false
	view.groups[1].units.append(enemy)
	if not Fire.prepare(view, "a", tracks).is_empty():
		tests._fail("visible opponents must not also contribute hidden fire")
		return false
	view.groups[1].units.clear()
	var plan := {"actions": exposed.duplicate(true), "runner": 3, "escort": 4,
			"proposal_score": 0.0, "objective_progress": 0}
	Fire.protect_companions(view, "a", plan, {}, Fire.prepare(view, "a", {2: {"unit": enemy,
			"age": 1, "cells": [Vector2i(3, 0)]}}))
	if plan.actions == exposed or plan.actions.front() not in PureStateLegalActions.get_legal_actions(view, 1):
		tests._fail("Preserve the supporting pair without exposing another mover to lethal fire")
		return false
	tests._pass("hidden coverage, phase order and visible handoff")
	return true
