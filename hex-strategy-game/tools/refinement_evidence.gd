extends RefCounted
## One private synthetic decision. Never attach this collector to settings or diagnostics.
const Dev = preload("res://tools/full_game_dev.gd")
const VERSION := 1

var reply_ids := []
var rows := []
var _successor_sha256 := ""


func begin(replies: Array) -> void:
	for reply in replies:
		reply_ids.append(PureStateHash.hash_value(reply))


func observe_successor(state: Dictionary) -> void:
	_successor_sha256 = PureStateHash.hash_state(state)


func record(rank: int, score: float) -> void:
	if rows.is_empty() or rows.back().rank != rank:
		rows.append({"rank": rank, "cells": []})
	# Preserve every bit through the ordinary precision-limited JSON writer.
	var bytes := PackedByteArray()
	bytes.resize(8)
	bytes.encode_double(0, score)
	rows.back().cells.append({"score_f64": bytes.hex_encode(), "successor_sha256": _successor_sha256})
	_successor_sha256 = ""


func _complete(depth: Dictionary, proposal: Dictionary) -> bool:
	if depth.interrupted_simulations != 0 or depth.candidates < 2 or depth.candidates != rows.size() \
			or depth.replies != reply_ids.size() or reply_ids.is_empty() or proposal.refined.size() != rows.size() \
			or depth.selected_rank != proposal.selected_rank:
		return false
	var seen := {}
	for id in reply_ids:
		if seen.has(id):
			return false
		seen[id] = true
	var ranks := {}
	for i in rows.size():
		var row: Dictionary = rows[i]
		var summary: Dictionary = proposal.refined[i]
		if row.rank != summary.rank or ranks.has(row.rank) or row.rank < 0 or row.rank >= proposal.plans.size() \
				or row.cells.size() != reply_ids.size():
			return false
		ranks[row.rank] = true
		var scores := []
		for cell in row.cells:
			var score: float = cell.score_f64.hex_decode().decode_double(0)
			if not is_finite(score) or cell.successor_sha256.is_empty():
				return false
			scores.append(score)
		var average: float = scores.reduce(func(a, b): return a + b, 0.0) / scores.size()
		if Dev._wire({"rank": row.rank, "worst": scores.min(), "average": average}) != Dev._wire(summary):
			return false
	return ranks.has(proposal.selected_rank)


func publish(row: Dictionary, side: String, view: Dictionary, depth: Dictionary, saved: Dictionary) -> bool:
	# A stop inside a follow-up can leave a pending digest. Never serialize it.
	_successor_sha256 = ""
	var work: Dictionary = row.work[side]
	var proposal: Variant = row.proposals[side]
	if view.get("observer_group") != side or view.get("turn_number", row.turn) != row.turn:
		return false
	var item := {"version": VERSION, "side": side, "turn": row.turn, "status": "unavailable",
		"observation_sha256": PureStateHash.hash_state(view),
		"work_sha256": PureStateHash.hash_value(Dev._wire(work)),
		"proposal_sha256": PureStateHash.hash_value(Dev._wire({"proposal": proposal}))}
	if work.completed_stage == 2:
		if depth.stop not in ["complete", "deadline", "no_contest"] or work.interrupted != (depth.stop == "deadline") \
				or (work.deadline_poll > 0) != work.interrupted:
			return false
		item.status = depth.stop
		if depth.stop == "complete":
			if not _complete(depth, proposal):
				return false
			item.reply_ids = reply_ids.duplicate()
			item.rows = rows.duplicate(true)
	if item.status != "complete":
		rows.clear()
		reply_ids.clear()
	if not saved.is_empty() and not matches(saved, side, item):
		return false
	if not row.has("refinement_evidence"):
		row.refinement_evidence = {}
	row.refinement_evidence[side] = item
	return true


## Compare the entire wire record against an independently repeated decision.
static func matches(saved: Dictionary, side: String, reproduced: Dictionary) -> bool:
	var entries = saved.get("refinement_evidence")
	var work = saved.get("work")
	var proposals = saved.get("proposals")
	return entries is Dictionary and entries.get(side) == Dev._wire(reproduced) \
		and work is Dictionary and work.get(side) is Dictionary \
		and PureStateHash.hash_value(Dev._wire(work[side])) == reproduced.work_sha256 \
		and saved.get("turn") == reproduced.turn and proposals is Dictionary and proposals.has(side) \
		and PureStateHash.hash_value(Dev._wire({"proposal": proposals[side]})) == reproduced.proposal_sha256


## Availability for verified rows only. Legacy summaries have no individual cells.
static func status(row: Dictionary, side: String) -> String:
	if not row.has("refinement_evidence"):
		return "unavailable"
	var entries = row.refinement_evidence
	if not entries is Dictionary or not entries.get(side) is Dictionary or entries[side].get("version") != VERSION:
		return "invalid"
	var value = entries[side].get("status")
	return value if value in ["complete", "deadline", "no_contest", "unavailable"] else "invalid"
