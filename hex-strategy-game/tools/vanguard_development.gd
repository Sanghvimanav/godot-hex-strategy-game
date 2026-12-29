extends RefCounted
## Public development only. Match the playable definition exactly.

const StrengthPlanner = preload("res://tools/vanguard_strength_planner.gd")
const Strength = preload("res://tools/vanguard_strength.gd")

static func settings(profile: Dictionary) -> Dictionary:
	if profile.size() != 4 or not profile.get("flags") is Dictionary:
		return {}
	if profile.name not in ["balanced", "tactical_balanced_reference", "tactical_vanguard", "tactical_vanguard_cached", "tactical_vanguard_strength", "tactical_vanguard_race", "tactical_vanguard_hold", "tactical_vanguard_return", "tactical_vanguard_retain", "tactical_vanguard_duel"] or profile.own != 4 or profile.replies != 4:
		return {}
	var actual := ArenaPlaytestScenario.search_settings("balanced" if profile.name in ["balanced", "tactical_balanced_reference"] else "tactical_vanguard", "handwritten")
	if profile.name in ["tactical_vanguard_retain", "tactical_vanguard_duel"]:
		actual["retain_attack"] = true
	if profile.name == "tactical_vanguard_duel":
		actual["duel_fix"] = true
	if profile.name == "tactical_vanguard_return":
		actual["early_return"] = true
	if profile.name == "tactical_vanguard_hold":
		actual["retain_hold"] = true
	if profile.name == "tactical_vanguard_race":
		actual["preserve_race"] = true
	if profile.name in ["tactical_vanguard_cached", "tactical_vanguard_strength", "tactical_vanguard_race", "tactical_vanguard_hold"]:
		actual["cache_formation"] = true
		actual["cache_cover_fire"] = true
	if profile.name == "tactical_vanguard_strength":
		actual = Strength.settings()
	var requested := GameplayAI.handwritten_settings(8, 4, 8, 4)
	for flag in profile.get("flags", {}):
		if requested.has(flag) or not profile.flags[flag] is bool or not profile.flags[flag]:
			return {}
		requested[flag] = true
	return actual if actual == requested else {}


## Replan outside timed decisions. Each seat has fresh observation memory.
static func audit(history: Array, challenger_group: String, control: Dictionary, trial: Dictionary) -> bool:
	var balanced := control == ArenaPlaytestScenario.search_settings("balanced", "handwritten")
	var reference := ArenaPlaytestScenario.search_settings("tactical_vanguard", "handwritten") if balanced else control
	var baseline := GameplayAI.new()
	var uncached := GameplayAI.new()
	var race := trial.has("preserve_race")
	var hold := trial.has("retain_hold")
	var flag := "retain_hold" if hold else "preserve_race"
	var variant := reference.duplicate(true)
	if race or hold:
		variant[flag] = true
	var opponent := GameplayAI.new()
	var candidate = load("res://trial/gameplay_ai.gd").new()
	var other := "zerg" if challenger_group == "terran" else "terran"
	for row in history:
		var state: Dictionary = row.state_before
		var turn := int(row.turn)
		var a: Dictionary = candidate.plan_turn(state, "rollout", turn, challenger_group, other, trial)
		var b := opponent.plan_turn(state, "rollout", turn, other, challenger_group, control)
		var shadow := baseline.plan_turn(state, "rollout", turn, challenger_group, other, reference)
		if not a.valid or not b.valid or not shadow.valid:
			return false
		var observed: Dictionary = a.observation
		# Only the measured guard annotates the public turn number.
		if balanced and trial == control:
			if observed.has("turn_number") or shadow.observation.get("turn_number") != turn:
				return false
			observed = observed.duplicate()
			observed["turn_number"] = turn
		if observed != shadow.observation:
			return false
		if a.settings != trial or b.settings != control or shadow.settings != reference:
			return false
		for result in [a, b, shadow]:
			var diagnostics: Dictionary = result.diagnostics
			if diagnostics.has("formation_reuses") != result.settings.has("cache_formation") \
					or diagnostics.has("cover_reuses") != result.settings.has("cache_cover_fire"):
				return false
			if diagnostics.has("retain_hold") != result.settings.has("retain_hold"):
				return false
			if diagnostics.has("preserve_race") != result.settings.has("preserve_race"):
				return false
			if diagnostics.has("duel_fix") != result.settings.has("duel_fix") \
					or diagnostics.has("early_return") != result.settings.has("early_return") \
					or diagnostics.has("retain_attack") != result.settings.has("retain_attack"):
				return false
			if diagnostics.has("retain_attack") and diagnostics.retain_attack.get("replacements", -1) not in [0, 1]:
				return false
			if diagnostics.simulations_run < 1 or diagnostics.simulations_run > 16:
				return false
		for side in [challenger_group, other]:
			var result: Dictionary = a if side == challenger_group else b
			var sims := int(result.diagnostics.simulations_run)
			if result.actions != row[side + "_actions"] or sims != row[side + "_search_simulations"]:
				return false
		var count: int = a.diagnostics.get("retain_attack", {}).get("replacements", 0)
		if not (balanced and trial == control) and shadow.actions != a.actions and count == 0 and not race and not hold and not trial.has("early_return"):
			return false
		row["retention_audit"] = {"replacements": count, "control_orders": shadow.actions,
			"changed": shadow.actions != a.actions}
		if balanced:
			row.retention_audit["shadow_profile"] = "tactical_vanguard"
		if trial.has("cache_formation"):
			var check := shadow
			if race or hold:
				check = uncached.plan_turn(state, "rollout", turn, challenger_group, other, variant)
				var eligible = a.diagnostics[flag].get("replaced" if hold else "eligible")
				if not check.valid or check.observation != observed or check.settings != variant \
						or not eligible is bool or check.diagnostics.get(flag) != a.diagnostics[flag] \
						or (row.retention_audit.changed and not eligible):
					return false
				row.retention_audit["hold_replaced" if hold else "race_eligible"] = eligible
			if a.actions != check.actions or a.diagnostics.ranked_results != check.diagnostics.ranked_results \
					or a.diagnostics.simulations_run != check.diagnostics.simulations_run:
				return false
			for key in ["formation_reuses", "cover_reuses"]:
				var count_used = a.diagnostics.get(key)
				if not count_used is int or count_used < 0 or 4 * count_used > 3 * a.diagnostics.simulations_run:
					return false
				row.retention_audit[key] = count_used
			if a.diagnostics.formation_reuses != a.diagnostics.cover_reuses:
				return false
		if trial.has("duel_fix"):
			if not a.diagnostics.duel_fix.get("active") is bool \
					or (a.diagnostics.duel_fix.active and count == 0) \
					or (not balanced and row.retention_audit.changed and not a.diagnostics.duel_fix.active):
				return false
			row.retention_audit["duel_active"] = a.diagnostics.duel_fix.active
		if trial.has("early_return"):
			var active = a.diagnostics.early_return.get("active")
			if not active is bool or (row.retention_audit.changed and not active):
				return false
			row.retention_audit["return_active"] = active
		row.erase("state_before")
		row.erase("state_after")
	return not history.is_empty()


## Fresh seats must reproduce the timed work and orders, independently of order replay.
static func audit_strength(history: Array, side: String, control: Dictionary, trial: Dictionary,
		trace: Array, times: Array) -> bool:
	return _audit_strength(history, side, control, trial, trace, times, load("res://trial/gameplay_ai.gd"), push_error)


static func _audit_strength(history: Array, side: String, control: Dictionary, trial: Dictionary,
		trace: Array, times: Array, policy: Script, report: Callable) -> bool:
	if history.is_empty() or history.size() != trace.size() or history.size() != times.size() \
			or trial != Strength.settings() or control != ArenaPlaytestScenario.search_settings("balanced", "handwritten"):
		report.call("Strength audit: invalid history, trace length or settings")
		return false
	var other := "terran" if side == "zerg" else "zerg"
	var candidate := StrengthPlanner.new(policy.new())
	var opponent := GameplayAI.new()
	var baseline := GameplayAI.new()
	var cached := trial.duplicate(true)
	cached.erase("strength_widen")
	for i in history.size():
		var row: Dictionary = history[i]
		var work: Dictionary = trace[i]
		if row.turn != i + 1 or times[i][side] > 5000 or times[i][other] > 5000 \
				or not work.get("elapsed_usec") is int or work.elapsed_usec <= 0 \
				or work.elapsed_usec / 1000.0 > times[i][side]:
			report.call("Strength audit: turn or timing mismatch turn=%d times_ms=%s work=%s" % [i + 1, times[i], work])
			return false
		var a := candidate.replay_turn(row.state_before, "rollout", row.turn, side, other, trial, work)
		var b := opponent.plan_turn(row.state_before, "rollout", row.turn, other, side, control)
		var shadow := baseline.plan_turn(row.state_before, "rollout", row.turn, side, other, cached)
		if not a.valid or not b.valid or not shadow.valid or a.observation != shadow.observation \
				or a.settings != trial or b.settings != control or shadow.settings != cached:
			report.call("Strength audit: invalid replan, observation or settings turn=%d error=%s" % [i + 1, a.get("error", "")])
			return false
		if a.actions != row[side + "_actions"] or b.actions != row[other + "_actions"]:
			report.call("Strength audit: order mismatch turn=%d recorded=%s fresh=%s" % [i + 1, work, candidate.trace[i]])
			return false
		if a.diagnostics.simulations_run != row[side + "_search_simulations"] \
				or b.diagnostics.simulations_run != row[other + "_search_simulations"]:
			report.call("Strength audit: simulation mismatch turn=%d recorded=%s fresh=%s" % [i + 1, work, candidate.trace[i]])
			return false
		var fresh: Dictionary = candidate.trace[i].duplicate(true)
		fresh.elapsed_usec = work.elapsed_usec
		if fresh != work:
			report.call("Strength audit: work mismatch turn=%d recorded=%s fresh=%s" % [i + 1, work, candidate.trace[i]])
			return false
		row.retention_audit = {"control_orders": shadow.actions, "changed": a.actions != shadow.actions,
				"shadow_profile": "tactical_vanguard_cached", "replacements": 0, "strength": work}
	return true
