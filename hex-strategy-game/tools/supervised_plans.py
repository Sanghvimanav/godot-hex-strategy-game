"""Pinned public development inputs. Schema 1 preserves the 2eaeb7e rosters."""
import json
import re

from mirrored_report import SEEDS
import research_pilot
import experiment_records
from research_controller import _validate_plan
from research_execution import paired_jobs


CHALLENGER = ("forecast_fire", "secure_entry", "vary_paths")
BASE = CHALLENGER + ("lead_shot", "spread_out")
PURSUIT = BASE + ("measured_guard", "fast_intercept")
LEAGUE = {
    "balanced": (),
    "tactical_challenger": CHALLENGER,
    "tactical_challenger_plus": BASE + ("fog_guard",),
    "tactical_pursuit": PURSUIT,
    "tactical_vanguard": PURSUIT + ("safe_exit", "supported_hold", "cover_fire"),
}


def profiles_for(opponent, track):
    flags = LEAGUE["tactical_vanguard"] + ("cache_formation", "cache_cover_fire")
    if track in ("both", "depth"):
        flags += ("vanguard_depth",)
    if track in ("both", "scoring"):
        flags += ("preserve_race", "race_shot")

    def profile(name, options):
        return dict(name=name, own=4, replies=4, flags=dict.fromkeys(options, True))
    return dict(champion=profile(opponent, LEAGUE[opponent]),
                challenger=profile("tactical_vanguard_" + track, flags))


SOURCE = "compact-v4-public-development-dec26"
BLOCKS = {"diagnostic": (710013, 710014), "fresh": tuple(range(710048, 710056))}
CHANGES = {
    "cached": "Cached Vanguard 4x4 shared control",
    "depth": "Selective continuation from cached Vanguard",
    "scoring": "Root preserve_race and race_shot on cached Vanguard",
    "both": "Root preserve_race and race_shot plus selective continuation",
}


def _tracks(sha, block, track, seeds):
    exp = f"exp-three-{block}-{track}"
    diagnostic = block == "diagnostic"
    plan = research_pilot.plan(exp, list(seeds),
        "The synthetic race choice changed with either intervention. " +
        ("Diagnose exposed losses using full histories." if diagnostic else
         "Estimate matched changes on fresh public openings. Keep exposed results separate."))
    profiles = profiles_for("balanced", track)
    revision = "git:" + sha
    plan.update(control_revision=revision, opponents=["balanced@" + revision],
                seconds_per_game=145, allow_retry=False,
                budget=dict(games=len(seeds)*2, compute_seconds=300*len(seeds), usd=0),
                success=("Identify changed decisions and outcomes with verified replay."
                         if diagnostic else "Require changed decisions, full resolution, >=2 pp gain over cached "
                         "above 1.96 paired opening SE and no material regression. Exploratory only."),
                failure="Stop on failed replay, illegal play, unfair information or either seat above 5000 ms. "
                        "Investigate new losses and >5 pp family or faction declines. Caps inconclusive, "
                        "also score as losses. No retry, iteration or promotion.")
    hypothesis = ("Measure cached Vanguard against Balanced." if track == "cached" else
                  CHANGES[track] + " improves matched score against Balanced.")
    return _record(plan, profiles, sha, CHANGES[track], hypothesis)


def _record(plan, profiles, sha, change, hypothesis):
    record = plan["record"]
    record["data_sources"][0]["source_id"] = SOURCE
    record.update(controlled_change=change, hypothesis=hypothesis)
    record["frozen_conditions"].update(code_revision="git:" + sha, rules_version=sha, fixture_or_seed_source=SOURCE,
        handwritten_evaluator=research_pilot.identity(profiles["champion"]),
        challenger=research_pilot.identity(profiles["challenger"]))
    return plan


def _depth(kind, sha, opponent, arm, seeds):
    survival = kind == "survival"
    name = opponent.removeprefix("tactical_").replace("_", "-")
    exp = f"exp-{kind}-{name}-{arm}"
    if survival:
        observation = ("In exp-race-balanced-revised two Zerg wins became losses. "
                       "Root plan credit masks companion orders and runner deaths. Separate exposed losses from fresh games.")
        hypothesis = "Checking runner survival with wider depth coverage saves races against "
        change = ("Depth with Command race protection" if arm == "original" else
                  "Search wider and qualify progress by survival and companion orders")
        target = "Restore both Zerg wins and retain four Terran results."
    else:
        observation = ("In exp-three-diagnostic-depth both Terran runners lost. "
                       "The two-ply evaluation can discard Command progress. Separate exposed losses from fresh games.")
        hypothesis = "Retaining viable Command progress in close depth choices saves races against "
        change = "Original depth" if arm == "original" else "Depth with Command race protection"
        target = "Both exposed Terran losses become wins or draws."
    plan = research_pilot.plan(exp, seeds, observation)
    rev = "git:" + sha
    profiles = profiles_for(opponent, "depth")
    n = 2 * len(seeds)
    plan.update(control_revision=rev, opponents=[opponent+"@"+rev], seconds_per_game=20,
                allow_retry=False, budget=dict(games=n, compute_seconds=(34 if survival else 45)*n, usd=0),
                success=(target if arm == "diagnostic" else
                         "Changed orders and resolved gain >=2pp above 1.96 paired opening SE against "
                         "Balanced without material regressions. League reported individually on shared openings."),
                failure="Stop on failed replay, illegal play, hidden information or either seat above 5000 ms. "
                        "Inspect new losses and >5pp declines. Caps inconclusive, also count as losses. No promotion.")
    return _record(plan, profiles, sha, change, hypothesis + opponent + ".")


def resolve(spec):
    if set(spec) != {"schema", "kind", "created_at", "checkout", "control", "challenger"} or type(spec["schema"]) is not int or spec["schema"] not in (1, 2):
        raise ValueError("Expected a versioned supervised plan")
    kind, old, new = spec["kind"], spec["control"], spec["challenger"]
    if (not all(re.fullmatch("[a-f0-9]{40}", sha) for sha in (spec["checkout"], old, new))
            or (old == new) != (kind == "tracks")):
        raise ValueError("Ambiguous policy revisions")
    current = spec["schema"] == 2
    if kind == "tracks":
        blocks = dict(diagnostic=SEEDS, fresh=range(710104, 710112)) if current else BLOCKS
        plans = [_tracks(new, block, track, seeds) for block, seeds in blocks.items() for track in CHANGES]
    else:
        start = {"race": 710056, "survival": 710072}[kind]
        seeds = [710013, 710014] if kind == "race" else [710013, 710014, 710057, 710068, 710069, 710070]
        if current:
            start = {"race": 710088, "survival": 710112}[kind]
            seeds = list(SEEDS)
        plans = [_depth(kind, new, "balanced", "diagnostic", seeds)]
        for opponent in LEAGUE:
            seeds = list(range(start, start + (16 if opponent == "balanced" else 8)))
            plans.extend([_depth(kind, old, opponent, "original", seeds),
                          _depth(kind, new, opponent, "revised", seeds)])
    for plan in plans:
        record = plan["record"]
        if current:
            # checkout() verifies only Vanguard depth differs between builds.
            record["frozen_conditions"]["rules_version"] = old
            plan["control_revision"] = "git:" + old
            plan["opponents"] = [match(plan)[0]["champion"]["name"] + "@git:" + old]
            record["experiment_id"] += "-v2"
            source = "track-a-v1" if "diagnostic" in record["experiment_id"] else "supervised-v2-development"
            record["data_sources"][0]["source_id"] = record["frozen_conditions"]["fixture_or_seed_source"] = source
            plan["success"] += " Require mirrored retention before widening."
            experiment_records.check_pools(record, {"datasets": []}, "diagnosis")
        record["created_at"] = record["pipeline"]["started_at"] = spec["created_at"]
        _validate_plan(plan)
    return plans


def match(plan):
    frozen = plan["record"]["frozen_conditions"]
    return (dict(champion=json.loads(frozen["handwritten_evaluator"]["configuration"]),
                 challenger=json.loads(frozen["challenger"]["configuration"])), paired_jobs(frozen["seeds"]))


def targets(kind, games):
    if kind == "tracks":
        return True
    results = {(g["scenario_seed"], g["challenger_group"]): g["winner_agent"] for g in games}
    saves = {(710013, "terran"), (710014, "terran")}
    wins = set()
    if kind == "survival":
        saves.add((710068, "terran"))
        wins = {(710057, "zerg"), (710070, "zerg"), (710069, "terran")}
    return (all(results.get(k) in ("draw", "challenger") for k in saves)
            and all(results.get(k) == "challenger" for k in wins))
