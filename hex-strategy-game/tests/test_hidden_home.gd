extends RefCounted

const Home = preload("res://src/simulation/hidden_home.gd")
const Fixtures = preload("res://tests/test_pure_state_opponent_response_search.gd")
const Orders = preload("res://tests/test_safe_exit.gd")


static func run_all(tests: Node) -> bool:
	var defender := Fixtures._make_unit(1, "res://src/unit/definitions/hydralisk.tres", Vector2i.ZERO)
	var enemy := Fixtures._make_unit(2, "res://src/unit/definitions/marine.tres", Vector2i(-4, 0))
	var world := {
		"hex_radius": 4, "tile_resources": {}, "command_hexes": {"zerg": [-3, 0], "terran": [3, 0]},
		"groups": [{"name": "zerg", "units": [defender]}, {"name": "terran", "units": [enemy]}],
	}
	var view := GameplayAI.new().observe(world, "defend", 4, "zerg")
	var tracks := {2: {"unit": enemy, "age": 2, "cells": [Vector2i(-4, 0)]}}
	var risk := Home.prepare(view, "zerg", tracks)
	var lead := Orders._order(view, 1, "move_short", [1, 0])
	var pool := [{"actions": [lead], "proposal_score": 0.0}]
	var saved := pool.duplicate(true)
	var plan := Home.propose(view, "zerg", pool, risk)
	if risk.is_empty() or risk.eta != 1 or plan.is_empty() or pool != saved:
		tests._fail("hidden arrival should propose a return without overwriting the lead")
		return false
	var move: Dictionary = plan.actions.front()
	if move not in PureStateLegalActions.get_legal_actions(view, 1) or HexGrid.hex_distance(
			move.end_point[0], move.end_point[1], -3, 0) != 2:
		tests._fail("defender must reach the exact firing ring by the hold turn")
		return false
	var score := Home.adjustment(view, "zerg", plan.actions, risk)
	if score <= Home.adjustment(view, "zerg", [lead], risk) or not Home.propose(view, "zerg", [plan], risk).is_empty():
		tests._fail("retain one ready defender")
		return false
	tracks[2].age = 5
	if Home.prepare(view, "zerg", tracks).weight >= risk.weight or not Home.prepare(world, "zerg", tracks).is_empty():
		tests._fail("discount stale sightings and require observer input")
		return false
	tracks[2].cells = [Vector2i(4, 0)]
	if not Home.prepare(view, "zerg", tracks).is_empty():
		tests._fail("distant possibilities should not recall a defender")
		return false
	defender.cell = [-1, 0]
	enemy.cell = [-3, 0]
	var visible := GameplayAI.new().observe(world, "reacquire", 1, "zerg")
	var urgent := Home.prepare(visible, "zerg", tracks)
	var advance := Orders._order(visible, 1, "move_short", [0, 0])
	var defense := Home.propose(visible, "zerg", [{"actions": [advance], "proposal_score": 1.0}], urgent)
	if not urgent.get("confirmed", false) or defense.is_empty() \
			or defense.actions[0] != Orders._order(visible, 1, "attack_hydralisk", [-3, 0]):
		tests._fail("A visible holder should replace the stale estimate and retain a legal shot")
		return false
	tests._pass("hidden Command defense respects capture deadline and sighting freshness")
	return true
