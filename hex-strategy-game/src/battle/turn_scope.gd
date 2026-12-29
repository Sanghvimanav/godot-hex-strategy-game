class_name TurnScope
extends RefCounted
## Match identity is stable across turns. A retry may address an older turn
## in this instance, while a live acknowledgement must address this turn.

var game_id: String
var instance_id: String
var turn: int


func _init(state: Dictionary, planning_turn := -1) -> void:
	game_id = state.game_id
	instance_id = state.instance_id
	turn = state.turn if planning_turn < 0 else planning_turn


func to_dict() -> Dictionary:
	return {"game_id": game_id, "instance_id": instance_id, "turn": turn}


func same_instance(packet: Dictionary) -> bool:
	return packet.get("game_id") == game_id and packet.get("instance_id") == instance_id


func matches(packet: Dictionary) -> bool:
	return same_instance(packet) and packet.get("turn") is int and packet.turn == turn


func owns_result(result: Dictionary) -> bool:
	return result.get("match_id") == game_id and result.get("instance_id") == instance_id
