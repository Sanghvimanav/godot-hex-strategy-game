"""Build a local, diagnostic-only research leaderboard from explicit completed experiments."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
import math
from pathlib import Path
from statistics import mean
import re
import sys

import arena_comparison
import handwritten_arena as arena
from research_controller import Controller
from research_evidence import load_screen
from research_execution import FAMILIES, SIDES, ROOT, digest, encode

DOCS = ROOT / "docs/ai"
WEIGHTS = dict(champion=30, strongest_research=20, specialists=25, historical=15, diverse=10)


def policy(profile):
    if not isinstance(profile["name"], str) or not profile["name"]:
        raise ValueError("missing policy name")
    if "specialist" in profile:
        if set(profile) != {"name", "specialist"} or profile["specialist"] not in ("predictive", "rush", "retreat"):
            raise ValueError("invalid specialist")
    elif (set(profile) - {"name", "own", "replies", "flags"}
          or any(type(profile[k]) is not int or not 1 <= profile[k] <= 8 for k in ("own", "replies"))
          or not isinstance(profile.get("flags", {}), dict)
          or set(profile.get("flags", {})) - arena.FLAGS
          or any(type(v) is not bool for v in profile.get("flags", {}).values())):
        raise ValueError("invalid policy")
    settings = dict(profile)
    settings.pop("name")
    flags = settings.pop("flags", {})
    return dict(settings, flags=sorted(key for key in flags if flags[key]))


def validate_roster(roster):
    groups = roster["opponents"]
    families = roster["families"]
    if (set(roster) != {"version", "rules_version", "opponents", "families"} or roster["version"] != 1
            or not re.fullmatch("[0-9a-f]{40}", roster["rules_version"])
            or not families or len(set(families)) != len(families) or set(families) - set(FAMILIES)
            or groups.keys() != WEIGHTS.keys() or not all(groups.values())):
        raise ValueError("invalid league roster")
    opponents = {}
    for category, profiles in groups.items():
        for profile in profiles:
            key = encode(policy(profile))
            name = profile["name"]
            if key in opponents or name in opponents.values():
                raise ValueError(f"duplicate policy: {opponents.get(key, name)} and {name}")
            if ("specialist" in profile) != (category == "specialists"):
                raise ValueError("wrong specialist category")
            opponents[key] = name
    if groups["champion"] != [dict(name="balanced", own=4, replies=4)]:
        raise ValueError("expected Balanced champion")
    return opponents


def rating(score, masses):
    """Conditional Hoeffding range using the combined weight of each opening."""
    def elo(p):
        if p <= 0:
            return -800
        if p >= 1:
            return 800
        return max(-800, min(800, 400 * math.log10(p / (1 - p))))

    result = dict(elo_difference=None, elo_interval95=None)
    if score is not None:
        result["elo_difference"] = elo(score)
        if len(masses) >= 2:
            radius = math.sqrt(math.log(40) * sum(w*w for w in masses.values()) / 2)
            result["elo_interval95"] = [elo(score - radius), elo(score + radius)]
    return result


def summary(games):
    counts = Counter(g["winner_agent"] for g in games)
    points = counts["challenger"] + counts["draw"] / 2
    resolved = len(games) - counts["unresolved"]
    score = points / resolved if resolved else None
    mass = Counter(g["scenario_seed"] for g in games if g["winner_agent"] != "unresolved")
    return dict(games=len(games), wins=counts["challenger"], draws=counts["draw"],
                losses=counts["champion"], unresolved=counts["unresolved"], resolved=resolved,
                openings=len({g["scenario_seed"] for g in games}), match_score=score,
                caps_as_losses=points / len(games) if games else None,
                **rating(score, {seed: n / resolved for seed, n in mass.items()}))


def breakdown(games, families):
    def split(field, values):
        return {v: summary([g for g in games if g[field] == v]) for v in values}
    return dict(summary(games), factions=split("challenger_group", SIDES),
                families=split("base_scenario_id", families))


def standings(roster, groups):
    families = roster["families"]
    categories, opponents = {}, {}
    mass = Counter()
    missing, unresolved = [], []
    score = sensitivity = 0
    for category, weight in WEIGHTS.items():
        profiles = roster["opponents"][category]
        cell_weight = weight / (100 * len(profiles) * len(families) * len(SIDES))
        category_games = []
        for profile in profiles:
            name = profile["name"]
            games = groups.get(name, [])
            category_games.extend(games)
            opponents[name] = breakdown(games, families)
            cells = defaultdict(list)
            for game in games:
                cells[game["base_scenario_id"], game["challenger_group"]].append(game)
            for family in families:
                for side in SIDES:
                    cell = cells[family, side]
                    stats = summary(cell)
                    if not cell:
                        missing.append([name, family, side])
                        continue
                    sensitivity += cell_weight * stats["caps_as_losses"]
                    if not stats["resolved"]:
                        unresolved.append([name, family, side])
                        continue
                    score += cell_weight * stats["match_score"]
                    for game in cell:
                        if game["winner_agent"] != "unresolved":
                            mass[game["scenario_seed"]] += cell_weight / stats["resolved"]
        categories[category] = breakdown(category_games, families)
    if missing or unresolved:
        score = None
    return dict(categories=categories, opponents=opponents, missing_cells=missing, unresolved_cells=unresolved,
                missing_opponents=sorted(opponents.keys() - groups.keys()), research_score=score,
                openings=len({g["scenario_seed"] for games in groups.values() for g in games}),
                research_caps_as_losses=None if missing else sensitivity, **rating(score, mass))


def comparisons(rows, candidates):
    """Match on opponent and verified opening. Average repeats before comparing."""
    def work(key):
        profile = candidates[key]["settings"]
        return profile["own"], profile["replies"], "selective_depth" in profile["flags"]

    pairs = {}
    for key, groups in rows.items():
        pairs[key] = defaultdict(lambda: defaultdict(list))
        for opponent, games in groups.items():
            for game in games:
                pairs[key][opponent, game["scenario_seed"]][game["challenger_group"]].append(game)
    order = sorted(rows, key=lambda k: (len(candidates[k]["settings"]["flags"]), k))
    for left, right in combinations(order, 2):
        a, b = pairs[left], pairs[right]
        matched = a.keys() & b.keys()
        by_opponent = defaultdict(list)
        for pair in sorted(matched):
            by_opponent[pair[0]].append(pair)
        deltas = {}
        for name, openings in by_opponent.items():
            resolved, sensitivity = [], []
            joint = unmatched = 0
            for pair in openings:
                seats, caps = [], []
                for side in SIDES:
                    x, y = summary(a[pair][side]), summary(b[pair][side])
                    caps.append(y["caps_as_losses"] - x["caps_as_losses"])
                    if x["resolved"] and y["resolved"]:
                        seats.append(y["match_score"] - x["match_score"])
                    elif x["resolved"] or y["resolved"]:
                        unmatched += 1
                joint += len(seats)
                if seats:
                    resolved.append(mean(seats))
                sensitivity.append(mean(caps))
            deltas[name] = dict(
                openings=len(openings), jointly_resolved_openings=len(resolved),
                jointly_resolved_seats=joint, unmatched_resolved_seats=unmatched,
                match_score_delta=mean(resolved) if resolved else None,
                caps_as_losses_delta=mean(sensitivity))
        yield dict(left=left, right=right, equal_work_limits=work(left) == work(right),
                   openings=len({seed for _, seed in matched}), unmatched_pairs=len(a.keys() ^ b.keys()),
                   opponents=deltas)


def leaderboard(roster, reports):
    revision = roster["rules_version"]
    opponents = validate_roster(roster)
    rows = defaultdict(lambda: defaultdict(list))
    seen, candidates, starts = {}, {}, {}
    pool = None
    for report in sorted(reports, key=lambda r: r["record"]["experiment_id"]):
        record = report["record"]
        exp = record["experiment_id"]
        frozen = record["frozen_conditions"]
        source = "validation" if "plan" in frozen else "development"
        if pool and pool != source:
            raise ValueError("mixed evidence pools")
        pool = source
        if exp in seen:
            raise ValueError("duplicate experiment")
        if record["status"] != "completed" or frozen["rules_version"] != revision:
            raise ValueError("incomplete or incompatible experiment")
        opponent = opponents.get(encode(policy(json.loads(frozen["handwritten_evaluator"]["configuration"]))))
        if not opponent:
            raise ValueError("opponent outside frozen roster")
        candidate = dict(revision=frozen["code_revision"], settings=policy(json.loads(frozen["challenger"]["configuration"])))
        key = digest(encode(candidate))
        candidates[key] = candidate
        games = report["games"]
        if not games or len(games) % 2:
            raise ValueError("expected complete mirrored games")
        for a, b in zip(games[::2], games[1::2]):
            arena_comparison.verify_pair(a, b)
            opening = (arena_comparison.opening(a), a["start_sha256"])
            if (a["base_scenario_id"] not in roster["families"]
                    or {a["challenger_group"], b["challenger_group"]} != set(SIDES)
                    or starts.setdefault(a["scenario_seed"], opening) != opening):
                raise ValueError("incompatible opening")
        seen[exp] = dict(candidate=key, opponent=opponent)
        rows[key][opponent].extend(report["games"])
    board = []
    for key, groups in sorted(rows.items()):
        board.append(dict(id=key, candidate=candidates[key], **standings(roster, groups)))
    board.sort(key=lambda r: (r["research_score"] is None, -(r["research_score"] or 0)))
    original = json.loads((DOCS / "original-opponent.json").read_text())
    reference = dict(revision=original["code_revision"], profile=original["champion_profile"],
                     settings=original["champion_settings"], additional_weight=0, status="incompatible_rules")
    if revision == original["rules_version"]:
        reference.update(status="alias", alias_of="balanced")
    return dict(version=1, leaderboard=board, experiments=seen, roster=roster, weights_percent=WEIGHTS,
                comparisons=list(comparisons(rows, candidates)),
                pool=pool, original=reference, roster_sha256=digest(encode(roster)),
                champion_qualification=None, human_evidence=None, diagnostic_only=True)


def sources(args):
    for folder in args.screen:
        record, manifest, _ = load_screen(folder)
        yield dict(record=record, games=manifest["games"])
    if args.experiment:
        if not args.root:
            raise ValueError("controller root required")
        controller = Controller(args.root)
        for exp in args.experiment:
            report = controller.report(exp)
            if report["record"]["status"] != "completed":
                raise ValueError("incomplete experiment")
            for game in report["games"]:
                controller.replay(exp, game["game_id"])
            yield report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roster", type=Path, default=DOCS / "research-league.json")
    parser.add_argument("--screen", type=Path, action="append", default=[])
    parser.add_argument("--root", type=Path)
    parser.add_argument("--experiment", action="append", default=[])
    args = parser.parse_args()
    try:
        print(json.dumps(leaderboard(json.loads(args.roster.read_text()), sources(args)), sort_keys=True, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.exit(json.dumps({"error": str(exc)}))
