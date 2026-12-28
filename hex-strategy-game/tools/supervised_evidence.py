"""Reverify supervised Arena receipts including the historical 2eaeb7e track audit."""
import math

import arena_comparison
import experiment_records
import research_execution as arena
from research_execution import SIDES, OUTCOME
from research_recovery import _summary
from supervised_plans import match

TRACKS = {"depth": {"vanguard_depth"}, "scoring": {"preserve_race", "race_shot"},
          "both": {"vanguard_depth", "preserve_race", "race_shot"}}


def verify(plan, gid, manifest, trace):
    matched = match(plan)
    game = arena.verify_match(plan, matched, gid, manifest, trace)
    profiles, jobs = matched
    for role, profile in profiles.items():
        settings = manifest[role + "_settings"]
        flags = {k: v for k, v in settings.items() if type(v) is bool}
        known = {"policy", "evaluator", "evaluator_settings", "own_max_actions_per_unit",
                 "opponent_max_actions_per_unit", "own_max_plans", "opponent_max_plans",
                 "fixed_other_group_actions", "exploration_profile", "exploration_seed"}
        if (flags != dict.fromkeys(arena.arena.FLAGS, False) | profile["flags"]
                or set(settings) - flags.keys() - known or settings.get("evaluator_settings", {}) != {}
                or game["metrics"][role]["target_misses"]):
            raise ValueError("Unexpected policy settings or late decision")
    track = profiles["challenger"]["name"].removeprefix("tactical_vanguard_")
    for row, timing in zip(trace["history"], trace["decision_times_ms"]):
        if track == "cached":
            if any(not 0 < timing[seat] <= 5000 for seat in SIDES):
                raise ValueError("Invalid cached decision timing")
            if any(not 1 <= row[seat + "_search_simulations"] <= 16 for seat in SIDES):
                raise ValueError("Invalid cached decision work")
            audit = row["retention_audit"]
            reuses = audit["formation_reuses"]
            if (audit["shadow_profile"] != "tactical_vanguard" or type(audit["replacements"]) is not int
                    or audit["replacements"] != 0 or type(audit["cover_reuses"]) is not int
                    or audit["changed"] is not False
                    or type(reuses) is not int or reuses != audit["cover_reuses"]
                    or not 0 <= 4*reuses <= 3*row[jobs[gid][1] + "_search_simulations"]
                    or audit["changed"] is not (audit["control_orders"] != row[jobs[gid][1] + "_actions"])):
                raise ValueError("Invalid cache audit")
        else:
            verify_track(row, jobs[gid][1], timing, track)
    return game


def inventory(controller, state, arm, plan):
    attempt = arm["attempt_id"]
    attempts = {attempt}
    for event in reversed(state["events"]):
        if event["action"] == "queue" and event["attempt_id"] in attempts and "replaces" in event:
            attempts.add(event["replaces"])
    charges = [e for e in state["events"] if e["action"] == "finish" and e["attempt"] in attempts]
    arm["charges"] = [{k: event[k] for k in ("attempt", "games", "seconds", "failed", "at")} for event in charges]
    arm.update(charged_games=sum(e["games"] for e in charges), charged_seconds=sum(e["seconds"] for e in charges))
    results = {source: _summary(state, source.split(":")[0])["results"]
               for source in set(arm["receipt_attempts"].values())}
    games = []
    for gid in arm["completed"]:
        source = arm["receipt_attempts"][gid]
        receipt = results[source][gid]
        data = arena.read(controller, source, receipt["sha256"])
        game = verify(plan, gid, data["manifest"], data["trace"])
        if OUTCOME[game["winner_agent"]] != receipt["outcome"]:
            raise ValueError("Conflicting game receipt")
        games.append(dict(game, replay=receipt["sha256"], attempt=source))
    return games


def completed_record(state, arm, games):
    attempt = arm["attempt_id"]
    plan = state["experiments"][attempt.split(":")[0]]["plan"]
    charges = arm["charges"]
    finish = charges[-1]
    if (finish["failed"] or finish["attempt"] != attempt or len(games) != plan["budget"]["games"]
            or finish["games"] != sum(g["attempt"] == attempt for g in games)):
        raise ValueError("Incomplete supervised settlement")
    for left, right in zip(games[::2], games[1::2]):
        arena_comparison.verify_pair(left, right)
    started = next(e["at"] for e in state["events"] if e["action"] == "reserve"
                   and e["attempt"] == charges[0]["attempt"])
    record = arena.complete(plan, games, started, arm["charged_seconds"], ended=finish["at"])
    record["measurements"][0]["raw_metrics"]["charges"] = charges
    return dict(record=experiment_records.validate_record(record), plan_sha256=arena.digest(arena.encode(plan)))


def persist_record(controller, plans, experiment_id):
    from research_recovery import Recovery
    view = Recovery(controller).preview(plans)
    arm = next(row for row in view["arms"] if row["experiment_id"] == experiment_id)
    state = controller.read_snapshot()
    attempt = arm["attempt_id"]
    exp = attempt.split(":")[0]
    games = inventory(controller, state, arm, state["experiments"][exp]["plan"])
    payload = completed_record(state, arm, games)
    try:
        digest = arena.store(controller, exp, attempt, payload, "important")
    except FileExistsError:
        # A previous writer may have stopped before registration or linkage.
        digest = arena.digest(arena.encode(payload))
        if arena.read(controller, attempt, digest) != payload:
            raise ValueError("Inconsistent supervised Experiment record")
        Recovery(controller).register(exp, attempt, digest, "important")
    controller.link_evidence(exp, attempt, "arena:" + digest, "Settled supervised development results")


def verify_record(controller, state, arm, games):
    attempt = arm["attempt_id"]
    item = state["experiments"][attempt.split(":")[0]]
    expected = completed_record(state, arm, games)
    digest = arena.digest(arena.encode(expected))
    links = [ref for ref in item["evidence"] if ref.startswith("arena:")]
    if not links:
        return False
    if links != ["arena:" + digest] or arena.read(controller, attempt, digest) != expected:
        raise ValueError("Missing or inconsistent supervised Experiment record")
    arm["record_sha256"] = digest
    return True


def verify_track(row, side, timing, track):
    audit = row.get("retention_audit")
    if (not isinstance(audit, dict)
            or set(audit) != {"control_orders", "changed", "shadow_profile", "replacements", "combined"}
            or audit["shadow_profile"] != "tactical_vanguard_cached"
            or type(audit["replacements"]) is not int or audit["replacements"] != 0
            or not isinstance(audit["control_orders"], list)
            or audit["changed"] is not (audit["control_orders"] != row[side + "_actions"])):
        raise ValueError("Invalid cached shadow")
    work = audit["combined"]
    if (not isinstance(work, dict) or set(work) != {
            "arm", "eligible", "base_actions", "base_simulations", "total_simulations",
            "depth", "deadline_poll", "elapsed_usec"}
            or work["arm"] != track or not isinstance(work["base_actions"], list)
            or not isinstance(work["eligible"], dict)
            or set(work["eligible"]) != TRACKS[track] - {"vanguard_depth"}
            or any(type(v) is not bool for v in work["eligible"].values())
            or (not any(work["eligible"].values()) and work["base_actions"] != audit["control_orders"])):
        raise ValueError("Invalid track or scoring intervention")
    other = next(s for s in SIDES if s != side)
    base, total, poll = work["base_simulations"], work["total_simulations"], work["deadline_poll"]
    if (any(type(row[s + "_search_simulations"]) is not int for s in SIDES)
            or not 1 <= row[other + "_search_simulations"] <= 16
            or type(base) is not int or not 1 <= base <= 16
            or type(total) is not int or total != row[side + "_search_simulations"]
            or type(poll) is not int or poll < 0):
        raise ValueError("Invalid track simulations")
    if (any(type(timing.get(s)) not in (int, float) or not 0 < timing[s] <= 5000 for s in SIDES)
            or type(work["elapsed_usec"]) is not int or not 0 < work["elapsed_usec"] / 1000 <= timing[side]
            or (poll and work["elapsed_usec"] < 4_500_000)):
        raise ValueError("Invalid track latency")
    changed = work["base_actions"] != row[side + "_actions"]
    if track == "scoring":
        if work["depth"] != {} or poll or changed or total != base:
            raise ValueError("Unexpected scoring continuation")
    else:
        verify_depth(work["depth"], base, total - base, poll, changed)


def verify_depth(depth, base, total, poll, changed):
    counts = {"total_simulations", "interrupted_simulations", "candidates", "replies", "selected_rank", "followups"}
    if (not isinstance(depth, dict) or set(depth) != counts | {"stop", "completed_rows", "changed"}
            or any(type(depth[k]) is not int for k in counts)
            or depth["total_simulations"] != total or depth["changed"] is not changed
            or depth["stop"] not in ("complete", "no_contest", "deadline")
            or (depth["stop"] == "deadline") != bool(poll)):
        raise ValueError("Invalid depth accounting")
    partial, follows = depth["interrupted_simulations"], depth["followups"]
    candidates, replies = depth["candidates"], depth["replies"]
    rows, selected = depth["completed_rows"], depth["selected_rank"]
    # Four root plans plus a possible VaryPaths proposal. Each can supply
    # one worst response in addition to the four ordinary replies.
    limit = min(5, base)
    if (not isinstance(rows, list) or not 0 <= len(rows) <= candidates <= limit
            or not 0 <= replies <= limit + 4 or not 0 <= partial <= total
            or not -1 <= selected < limit or (selected == -1) != (poll == 1)):
        raise ValueError("Invalid depth dimensions")
    if not replies:
        if (total or follows or rows or changed or
                not ((poll == 1 and candidates == 0) or (poll == 2 and candidates >= 2)
                     or (depth["stop"] == "no_contest" and candidates == 1))):
            raise ValueError("Invalid depth setup")
        return
    if (candidates < 2 or depth["stop"] == "no_contest" or bool(poll) != (len(rows) < candidates)
            or any(not isinstance(r, dict) or set(r) != {"rank", "worst", "average"}
                   or type(r["rank"]) is not int or not 0 <= r["rank"] < limit
                   or any(type(r[k]) not in (int, float) or not math.isfinite(r[k]) for k in ("worst", "average"))
                   for r in rows)
            or len({r["rank"] for r in rows}) != len(rows)
            or (rows and selected not in {r["rank"] for r in rows})
            or changed != bool(rows and selected != rows[0]["rank"])):
        raise ValueError("Invalid completed depth rows")
    if not depth_work_possible(len(rows) * replies, replies, total, partial, follows, poll):
        raise ValueError("Invalid depth work or cutoff")


def depth_work_possible(cells, replies, total, partial, follows, poll):
    # Each cell simulates one joint turn, then optionally searches up to
    # (8 plans + one proposal) x 4 replies. Only the last cell may be cut.
    extra = total - partial - cells
    if not 0 <= follows <= cells + replies or extra < 0:
        return False
    if not poll:
        return not partial and follows <= cells and follows <= extra <= 36 * follows
    for done in range(max(0, follows - replies), min(follows, cells) + 1):
        if not done <= extra <= 36 * done:
            continue
        for started in range(int(partial > 0), min(partial, replies) + 1):
            pending = follows - done
            if pending > started:
                continue
            # Two setup polls. Each root cell polls before and after, plus
            # one nonterminal check. A completed follow-up adds two setup
            # polls, one proposal poll and one poll per simulation.
            n = cells + started
            minimum = 2 + 2*n + 4*follows + total - n
            maximum = minimum + n - follows
            if pending <= partial - started <= 36 * pending:
                if minimum + (started == 0) <= poll <= maximum + (started < replies):
                    return True
            if started == pending:
                continue
            # Bound the simulations in the last (unfinished) follow-up
            # after allocating 1..36 to each completed one in this row.
            least = max(0, partial - started - 36 * pending)
            most = min(35, partial - started - pending)
            if least > most:
                continue
            # Before any simulation the cutoff can land in setup. After
            # one, both setup polls and the positive poll are mandatory.
            # A VaryPaths proposal can add a further poll only once eight
            # own plans have run (smaller pools already span every order).
            # Past 8 x 4 simulations that proposal must have run.
            setup = 3 if least else 0
            if minimum + setup + (least > 32) <= poll <= maximum + 2 + (most >= 8):
                return True
    return False
