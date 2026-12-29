extends RefCounted

const Guard = preload("res://src/simulation/fog_guard.gd")


static func revise(state: Dictionary, side: String, candidates: Array, replies: Array) -> Array:
	return Guard.revise(state, side, candidates, replies, true)


static func adjust(state: Dictionary, side: String, actions: Array, replies: Array, breakdown: Dictionary) -> Dictionary:
	return Guard.adjust(state, side, actions, replies, breakdown, true)
