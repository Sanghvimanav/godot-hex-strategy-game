"""Read-only, postgame triage for matched Arena screens."""
from fractions import Fraction
import json
import math
from pathlib import Path
import re

from arena_comparison import opening, signature
from research_evidence import load_screen
from handwritten_arena import TARGET_MS
from specialist_report import retreats

SIDES = ("terran", "zerg")
BLOCKERS = ("critical_tactical_failure", "material_latency_regression")


def first_difference(left, right):
    for turn, (a, b) in enumerate(zip(left, right), 1):
        changed = [s for s in SIDES if signature(a[s+"_actions"]) != signature(b[s+"_actions"])]
        if changed:
            return dict(turn=turn, changed_orders=changed)
    raise ValueError("Changed outcome without a replayable order divergence")


def read_run(ref, controller):
    if controller is None:
        record, manifest, traces = load_screen(Path(ref))
        games = manifest["games"]
    else:
        run = controller.report(ref)
        record, games = run["record"], run["games"]
        if record["experiment_id"] != ref or record["status"] != "completed":
            raise ValueError("Expected completed controller evidence")
        traces = [controller.replay(ref, g["game_id"]) for g in games]
    exp = record["experiment_id"]
    if not re.fullmatch(r"exp-[a-z0-9-]+", exp) or not games or len(games) != len(traces):
        raise ValueError("Invalid experiment")
    for g, t in zip(games, traces):
        history = t["history"]
        evidence = (record, g, t, *history)
        if (g["valid"] is not True or len(history) != g["turns_played"]
                or len(t["decision_times_ms"]) != len(history)
                or any(g[k] != t[k] for k in ("game_id", "pair_id", "winner_agent"))
                or any(row.get("illegal_action") or row.get("hidden_information_leak")
                       or row.get("legal_play", True) is not True
                       or row.get("fair_information", True) is not True for row in evidence)
                or any(turn["turn"] != i for i, turn in enumerate(history, 1))
                or any(type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0
                       for timing in t["decision_times_ms"] for ms in timing.values())):
            raise ValueError("Invalid replay or conduct")
    return exp, record["frozen_conditions"], games, traces


def matched(pairs, controller):
    expected = {}
    seen = set()
    opponents = {}
    for pair in pairs:
        left, right = (read_run(ref, controller) for ref in pair)
        control, a, old, baseline = left
        trial, b, new, candidate = right
        for role, frozen in (("control", a), ("trial", b)):
            identity = [frozen[k] for k in ("code_revision", "rules_version", "execution", "challenger")]
            if expected.setdefault(role, identity) != identity:
                raise ValueError("Mixed tested policies or conditions")
        policies = [json.loads(f["challenger"]["configuration"]) for f in (a, b)]
        if (control == trial or any(policies[0][k] != policies[1][k] for k in ("own", "replies")) or len(old) != len(new)
                or any(a[k] != b[k] for k in ("rules_version", "execution", "handwritten_evaluator"))):
            raise ValueError("Unmatched runs")
        opponent = json.loads(a["handwritten_evaluator"]["configuration"])
        if opponents.setdefault(opponent["name"], opponent) != opponent:
            raise ValueError("Mixed opponent policies")
        for g, h, x, y in zip(old, new, baseline, candidate):
            policy = {k: v for k, v in opponent.items() if k != "name"}
            key = (json.dumps(policy, sort_keys=True), g["game_id"])
            if (key in seen or opening(g) != opening(h)
                    or any(g[k] != h[k] for k in ("game_id", "challenger_group", "start_sha256"))):
                raise ValueError("Duplicate or unmatched replay")
            seen.add(key)
            yield control, trial, opponent, g, h, x, y
    if not seen:
        raise ValueError("Expected matched runs")


def scores(rows):
    result = {}
    values = []
    for arm in ("control", "trial"):
        outcomes = [row[arm] for row in rows]
        w, d, l, u = (outcomes.count(k) for k in ("challenger", "draw", "champion", "unresolved"))
        points = Fraction(2*w + d, 2)
        value = points / (w+d+l) if w+d+l else None
        values.append(value)
        result[arm] = dict(wins=w, draws=d, losses=l, unresolved=u,
                           score=float(value) if value is not None else None,
                           caps_as_losses=float(points / len(rows)))
    delta = None if None in values else (values[1] - values[0])*100
    return dict(result, delta_pp=None if delta is None else float(delta),
                investigate=None if delta is None else delta < -5)


def focus(actions):
    targets = [tuple(a["end_point"]) for a in actions if a["action_key"].startswith("attack_")]
    return len(targets) > len(set(targets))


def measures(games):
    times = []
    conceded = captures = focused = moved = away = 0
    for g, trace in games:
        side = g["challenger_group"]
        times.extend(row[side] for row in trace["decision_times_ms"])
        for turn in trace["history"]:
            completed = turn["command_hex_capture_completed"]
            captures += completed[side]
            conceded += completed[g["champion_group"]]
            actions = turn[side + "_actions"]
            focused += focus(actions)
            moved += sum(bool(a["path"]) for a in actions)
            if away is not None:
                away = away + retreats(turn, side) if "state_before" in turn else None
    times.sort()
    return dict(decisions=len(times), p95_ms=times[(95*len(times)-1)//100],
                target_misses=sum(t > TARGET_MS for t in times), captures_conceded=conceded,
                captures_completed=captures, same_cell_attack_turns=focused,
                move_orders=moved, retreat_orders=away, opponent_response_coverage=None,
                preventable_captures=None, coordinated_eliminations=None)


def hypotheses(opponent, game, left, right, difference):
    side = game["challenger_group"]
    index = difference["turn"] - 1
    old, new = (trace["history"][index][side + "_actions"] for trace in (left, right))
    if game["termination_reason"] == "command_hex_capture":
        yield "command_defense", 1
    if opponent.get("specialist") == "retreat":
        yield "retreat_punishment", 1
    if side in difference["changed_orders"]:
        yield side + "_forecast", 3
        if side == "terran" and any(a["path"] for a in old + new):
            yield "terran_positioning", 2
        if focus(old) != focus(new):
            yield "focus_fire", 2


def rank(losses):
    groups = {}
    for i, loss in enumerate(losses, 1):
        for topic, effort in loss["hypotheses"].items():
            group = groups.setdefault(topic, dict(hypothesis=topic, effort=effort, losses=[]))
            group["losses"].append(i)
    for group in groups.values():
        cases = [losses[i-1] for i in group["losses"]]
        wins = sum(c["previous"] == "challenger" for c in cases)
        draws = sum(c["previous"] == "draw" for c in cases)
        families = len({c["family"] for c in cases})
        opponents = len({c["opponent"] for c in cases})
        openings = len({c["opening"] for c in cases})
        # Recurrence on distinct openings is a proxy. No independent reruns here.
        priority = (2*wins + draws + len(cases)) * (families + opponents) * openings / group["effort"]
        group.update(former_wins=wins, lost_points=wins + draws/2, frequency=len(cases),
                     families=families, opponents=opponents, distinct_openings=openings,
                     priority=priority, verified_repeats=None)
    return sorted(groups.values(), key=lambda r: (-r["priority"], r["hypothesis"]))


def report(pairs, controller=None, findings=()):
    reviews = {}
    if not isinstance(findings, (list, tuple)):
        raise ValueError("Expected findings list")
    for item in findings:
        reason = item["finding"]
        if reason not in BLOCKERS:
            raise ValueError("Rejected conduct or unsupported finding")
        reviews.setdefault((item["experiment_id"], item["game_id"]), set()).add(reason)
    result = dict(schema_version=1, diagnostic_only=True, new_losses=[], blocking_findings=[])
    blocks = set()
    rows = []
    arms = dict(control=[], trial=[])
    for control, trial, opponent, a, b, x, y in matched(pairs, controller):
        arms["control"].append((a, x))
        arms["trial"].append((b, y))
        side = b["challenger_group"]
        name = opponent["name"]
        if not re.fullmatch("[a-zA-Z0-9_-]+", name):
            raise ValueError("Invalid opponent ID")
        rows.append(dict(faction=side, family=b["base_scenario_id"], opponent=name,
                         matchup=name+"/"+side, control=a["winner_agent"], trial=b["winner_agent"]))
        flags = reviews.pop((trial, b["game_id"]), set())
        flags.update(reason for reason in BLOCKERS if any(
            row.get(reason) for row in (b, y, *y["history"])))
        flags = sorted(flags)
        blocks.update(flags)
        result["blocking_findings"].extend(
            dict(experiment_id=trial, game_id=b["game_id"], finding=reason) for reason in flags)
        if b["winner_agent"] == "champion" and a["winner_agent"] != "champion":
            diff = first_difference(x["history"], y["history"])
            result["new_losses"].append(dict(
                family=b["base_scenario_id"], opponent=name, opening=b["pair_id"],
                hypotheses=dict(hypotheses(opponent, b, x, y, diff)),
                control=[control, a["game_id"]], trial=[trial, b["game_id"]],
                first_difference=diff,
                previous=a["winner_agent"], termination=b["termination_reason"],
                cause=None, findings=flags))
    if reviews:
        raise ValueError("Unmatched findings")
    result["ranking"] = rank(result["new_losses"])
    result["overall"] = scores(rows)
    for field in ("family", "faction", "opponent", "matchup"):
        result[field] = {v: scores([r for r in rows if r[field] == v]) for v in sorted({r[field] for r in rows})}
    resolved = {k: v["trial"]["score"] for k, v in result["matchup"].items() if v["trial"]["score"] is not None}
    result["worst_matchups"] = [k for k, score in resolved.items() if score == min(resolved.values())]
    result["measures"] = {arm: measures(games) for arm, games in arms.items()}
    for side, summary in result["faction"].items():
        summary["measures"] = {
            arm: measures([(g, t) for g, t in games if g["challenger_group"] == side])
            for arm, games in arms.items()
        }
    if result["measures"]["trial"]["target_misses"]:
        blocks.add("turn_budget_exceeded")
    result["blocks"] = sorted(blocks)
    return result


if __name__ == "__main__":
    import argparse
    import sys
    from research_controller import Controller

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="Controller root for paired experiment IDs")
    parser.add_argument("--findings", type=Path, help="Local JSON list of reviewed trial findings")
    parser.add_argument("runs", nargs="+", help="Control and trial folders or controller experiment IDs")
    args = parser.parse_args()
    try:
        if len(args.runs) % 2:
            raise ValueError("Expected pairs")
        output = report(zip(args.runs[::2], args.runs[1::2]),
                        Controller(args.root) if args.root else None,
                        json.loads(args.findings.read_text()) if args.findings else ())
        print(json.dumps(output, indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, LookupError, AttributeError, ArithmeticError, RuntimeError):
        sys.exit(json.dumps({"error": "Invalid weakness evidence"}))
