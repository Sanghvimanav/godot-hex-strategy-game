"""Read-only full-game evidence review. Never changes the champion."""
import hashlib
import json
import math
import random
from types import MappingProxyType

import experiment_records as records
from handwritten_arena import FLAGS, identity

VERSION = "full-game-v1"
SENTINEL_VERSION = "full-game-v2"
COMMAND_VERSION = "full-game-v3"
COMMAND_TIMING = "economy_command_v1 suite 2, Command and elimination at 60-turn cap, interruptible Expert both seats, reject beyond 5000 ms"
EXPERT_TIMING = "economy_transfer_v1, elimination at 60-turn cap, interruptible Expert both seats, reject beyond 5000 ms"
SCREENED_TIMINGS = {SENTINEL_VERSION: EXPERT_TIMING, COMMAND_VERSION: COMMAND_TIMING}
SNAPSHOT = MappingProxyType({"benchmark": "decisive_full_game", "purpose": "confirmation",
            "min_score": 0.55, "min_resolution": 0.8, "lower_endpoint_exclusive": 0.5,
            "confidence": 0.95, "bootstrap_samples": 10000, "bootstrap_seed": 125})
FACTIONS = ("terran", "zerg")
COMMAND_OUTCOMES = {"command_hex_capture": ("win", "loss"),
                    "simultaneous_command_hex_capture": ("draw",),
                    "elimination": ("win", "loss", "draw"), "turn_limit": ("turn_cap",)}
POINTS = {"win": 2, "draw": 1, "loss": 0, "turn_cap": None, "unresolved": None}


def conditions_digest(record):
    frozen = json.dumps(record["frozen_conditions"], sort_keys=True, allow_nan=False)
    return hashlib.sha256(frozen.encode()).hexdigest()


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def screened_identity(profile):
    from sentinel_screen import roster
    snapshot = roster()["terran"][profile["name"]]
    return dict(identity(profile), configuration=json.dumps(snapshot, sort_keys=True))


def _check_protocol(record):
    frozen = record["frozen_conditions"]
    plan = frozen["plan"]
    _require(set(frozen) == {"plan", "code_revision", "rules_version", "fixture_or_seed_source",
                             "challenger", "handwritten_evaluator", "execution"}
             and set(frozen["execution"]) <= {"runner_type", "worker_count", "hardware", "timing",
                                               "decision_time_budget_ms", "cpu_model", "godot_version"}
             and set(plan) == {"experiment_id", "hypothesis", "benchmark", "comparison",
                               "champion", "challenger", "seeds", "repeats", "game_cap",
                               "seconds_cap", "incremental_usd"}
             and plan["experiment_id"] == record["experiment_id"]
             and plan["benchmark"] == SNAPSHOT["benchmark"],
             "expected decisive full-game benchmark and matching experiment")
    revision = frozen["rules_version"]
    _require(records.COMMIT_SHA_PATTERN.fullmatch(revision)
             and frozen["code_revision"] == "git:" + revision,
             "incompatible rules or code revision")
    champion = dict(name="balanced", own=4, replies=4)
    version = record["promotion_gate"]["gate_version"]
    if version in SCREENED_TIMINGS:
        candidate = dict(name="vanguard_sentinel", own=4, replies=4)
        _require(plan["comparison"] == "search" and plan["champion"] == champion
                 and plan["challenger"] == candidate
                 and frozen["challenger"] == screened_identity(candidate)
                 and frozen["handwritten_evaluator"] == screened_identity(champion)
                 and frozen["execution"]["decision_time_budget_ms"] == 5000
                 and frozen["execution"]["timing"] == SCREENED_TIMINGS[version]
                 and frozen["execution"]["worker_count"] == 1,
                 "expected screened Sentinel and Balanced at Expert")
        return
    _require(plan["champion"] == champion and frozen["handwritten_evaluator"] == identity(champion)
             and frozen["execution"]["decision_time_budget_ms"] == 5000,
             "expected incumbent Balanced and current decision budget")
    candidate = plan["challenger"]
    policy = frozen["challenger"]
    flags = candidate.get("flags", {})
    _require(set(candidate) <= {"name", "own", "replies", "flags"}
             and candidate["name"] != champion["name"]
             and all(type(candidate[k]) is int and 1 <= candidate[k] <= 8 for k in ("own", "replies"))
             and isinstance(flags, dict) and set(flags) <= FLAGS
             and all(type(v) is bool for v in flags.values())
             and policy["identifier"] == candidate["name"]
             and policy["configuration"] == json.dumps(candidate, sort_keys=True),
             "incompatible challenger settings")
    if plan["comparison"] == "evaluator_only":
        _require(candidate["own"] == candidate["replies"] == 4 and not any(flags.values())
                 and policy["kind"] != "handwritten" and policy["model_or_checkpoint"] != "not_applicable",
                 "evaluator comparison requires a distinct evaluator at the same search budget")
    else:
        _require(plan["comparison"] == "search" and policy == identity(candidate)
                 and (candidate["own"] != 4 or candidate["replies"] != 4 or any(flags.values())),
                 "expected distinct handwritten search settings")


def preflight(record, registry, *, approved_version=None, approved_conditions_sha256=None):
    """Check a frozen Experiment before confirmation. Any exception must stop dispatch."""
    version = record["promotion_gate"]["gate_version"]
    _require(version in (VERSION, *SCREENED_TIMINGS) and approved_version == version, "owner approval of this evaluation version required")
    digest = conditions_digest(record)
    _require(approved_conditions_sha256 == digest, "owner approval of these frozen conditions required")
    records.check_pools(record, registry, "confirmation")
    stamp = record["promotion_gate"]
    _require(stamp == {"gate_version": version, "snapshot": SNAPSHOT, "state": "not_assessed"}
             and record["status"] == "planned" and "backfill" not in record,
             "expected frozen full-game plan and approved snapshot")
    pipeline = record["pipeline"]
    _require(not any(record[k] for k in ("raw_evidence", "measurements", "amendments"))
             and record["evidence_quality"] == "not_yet_measured"
             and not pipeline["cycles"] and set(pipeline) == {"started_at", "cycles", "training_source_ids"},
             "require a clean unmeasured plan")
    _check_protocol(record)
    frozen = record["frozen_conditions"]
    source = frozen["fixture_or_seed_source"]
    _require(record["pipeline"]["training_source_ids"] is not None
             and [s["role"] for s in record["data_sources"] if s["source_id"] == source]
             == ["unfamiliar_evaluation"], "declare training lineage and unfamiliar evaluation")
    plan = frozen["plan"]
    seeds = plan["seeds"]
    dataset = next((d for d in registry["datasets"] if d["source_id"] == source), None)
    _require(dataset is not None, "require a registered confirmation dataset")
    traces = dataset.get("trace_sha256", [])
    _require(len({trace.lower() for trace in traces}) == len(traces), "duplicate opening trace")
    _require(isinstance(seeds, list) and all(type(s) is int for s in seeds)
             and len(set(seeds)) == len(seeds) >= 2
             and dataset["seeds"] == seeds,
             "require distinct independent registered openings")
    _require(type(plan["repeats"]) is int and plan["repeats"] > 0
             and type(plan["game_cap"]) is int
             and plan["game_cap"] == 2 * len(seeds) * plan["repeats"]
             and _finite(plan["seconds_cap"]) and plan["seconds_cap"] > 0
             and _finite(plan["incremental_usd"]) and plan["incremental_usd"] == 0,
             "require frozen paired sample and resource caps")
    if version in SCREENED_TIMINGS:
        _require(not set(seeds).intersection(range(101, 107)), "public opening in confirmation")
        shares = [sum(seed % 6 == cell for seed in seeds) for cell in range(6)]
        _require(len(set(shares)) == 1 and all(0 < seed < 2**31 for seed in seeds)
                 and type(plan["seconds_cap"]) is int and plan["seconds_cap"] <= 3600
                 and plan["game_cap"] <= 10000, "require balanced opening strata and bounded compute")
    return digest


def _groups(record, games, digest):
    plan = record["frozen_conditions"]["plan"]
    groups = {seed: [] for seed in sorted(plan["seeds"])}
    seen = set()
    _require(isinstance(games, list), "expected game list")
    for row in games:
        _require(row["conditions_sha256"] == digest, "incompatible rules or execution conditions")
        seed, repeat, faction = row["seed"], row["repeat"], row["faction"]
        key = seed, repeat, faction
        _require(type(seed) is int and seed in groups and type(repeat) is int
                 and 0 <= repeat < plan["repeats"] and faction in FACTIONS and key not in seen,
                 "duplicate or unplanned assignment")
        seen.add(key)
        _require(row["outcome"] in POINTS and _finite(row["max_decision_ms"])
                 and row["max_decision_ms"] >= 0, "invalid result or timing")
        if record["promotion_gate"]["gate_version"] == COMMAND_VERSION:
            _require(row["outcome"] in COMMAND_OUTCOMES.get(row.get("termination_reason"), ()),
                     "invalid Command outcome or termination")
        groups[seed].append(POINTS[row["outcome"]])
    return groups


def review(record, registry, games, safeguards, *, approved_version=None, approved_conditions_sha256=None):
    report = {"gate_version": VERSION, "verdict": "blocked", "reasons": [],
              "metrics": {}, "investigations": []}
    try:
        if record["promotion_gate"]["gate_version"] not in (VERSION, *SCREENED_TIMINGS):
            report.update(verdict="diagnostic_only", reasons=["requires full-game evidence"])
            return report
        report["gate_version"] = record["promotion_gate"]["gate_version"]
        digest = preflight(record, registry, approved_version=approved_version,
                           approved_conditions_sha256=approved_conditions_sha256)
        groups = _groups(record, games, digest)
        _require(safeguards.get("conditions_sha256") == digest, "safeguards belong to another freeze")
        failures = _check_safeguards(report, record, games, safeguards)
        _evaluate(report, record, groups, games)
        if failures:
            report["verdict"] = "fail"
            report["reasons"].extend(failures)
    except ValueError as error:
        report["reasons"].append(str(error))
    except (KeyError, TypeError, AttributeError, OverflowError, IndexError):
        report["reasons"].append("invalid or missing evidence")
    return report


def descriptive_interval(games):
    """Resample verified openings only, without assigning any gate verdict."""
    groups = {}
    for game in games:
        scores = groups.setdefault(game["seed"], [])
        points = POINTS[game["outcome"]]
        if points is not None:
            scores.append(points)
    return _interval([(sum(groups[key]), len(groups[key])) for key in sorted(groups)]) if groups else None


def _interval(clusters):
    # Resample sufficient statistics, never individual seats or repeat games.
    rng = random.Random(SNAPSHOT["bootstrap_seed"])
    n = SNAPSHOT["bootstrap_samples"]
    scores = []
    for _ in range(n):
        points = resolved = 0
        for _ in clusters:
            p, r = rng.choice(clusters)
            points += p
            resolved += r
        if not resolved:
            return None
        scores.append(points / (2 * resolved))
    scores.sort()
    return [scores[n // 40 - 1], scores[39 * n // 40 - 1]]


def _evaluate(report, record, groups, games):
    count = len(games)
    cap = record["frozen_conditions"]["plan"]["game_cap"]
    clusters = []
    for group in groups.values():
        scores = [p for p in group if p is not None]
        clusters.append((sum(scores), len(scores)))
    points = sum(p for p, r in clusters)
    resolved = sum(r for p, r in clusters)
    score = points / (2 * resolved) if resolved else None
    resolution = resolved / count if count else 0
    metrics = report["metrics"]
    metrics.update(games=count, planned=cap, resolved=resolved, resolution=resolution,
                   score=score, interval_95=None,
                   turn_caps=sum(row["outcome"] == "turn_cap" for row in games),
                   score_unresolved_as_losses=points / (2 * count) if count else None)
    report["verdict"] = "inconclusive"
    reasons = report["reasons"]
    if count < cap:
        reasons.append("incomplete sample at cap")
        return
    if resolution < SNAPSHOT["min_resolution"]:
        reasons.append("insufficient resolution")
        return
    interval = metrics["interval_95"] = _interval(clusters)
    if score < SNAPSHOT["min_score"]:
        reasons.append("score below 55%")
        report["verdict"] = "fail"
    elif not interval or interval[0] <= SNAPSHOT["lower_endpoint_exclusive"]:
        reasons.append("insufficient confidence at cap")
    else:
        report["verdict"] = "pass"


def _check_safeguards(report, record, games, safeguards):
    required = ("unfamiliar_improvement", "no_critical_failures", "no_major_league_weakness",
                "fair_information", "legal_play")
    _require(all(type(safeguards[name]) is bool for name in required), "missing safeguard evidence")
    deltas = safeguards["family_deltas"]
    regressions = safeguards["material_faction_regressions"]
    _require(isinstance(deltas, dict) and deltas
             and all(isinstance(name, str) and name.strip() and _finite(delta) and abs(delta) <= 1
                     for name, delta in deltas.items()), "invalid family evidence")
    _require(isinstance(regressions, dict) and set(regressions) == set(FACTIONS)
             and all(type(flag) is bool for flag in regressions.values()), "invalid faction evidence")
    report["investigations"] = (
        [f"family:{name}" for name, delta in sorted(deltas.items()) if delta < -0.05]
        + [f"faction:{name}" for name in FACTIONS if regressions[name]])
    failures = [f"failed safeguard: {name}" for name in required if not safeguards[name]]
    budget = record["frozen_conditions"]["execution"]["decision_time_budget_ms"]
    peak = max((row["max_decision_ms"] for row in games), default=None)
    report["metrics"].update(max_decision_ms=peak, decision_time_budget_ms=budget)
    if peak is not None and peak > budget:
        failures.append("decision time budget exceeded")
    return failures
