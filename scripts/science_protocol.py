"""Private S01 proposal. No launches, approval writes or training here."""
import json

from factory_research import ROOT, digest, encode
from experiment_records import check_pools
from research_learning import validate_dispatch
from research_resources import Request
from tactical_openings import opening, seeds
from tactical_reservations import opening_family, reserve_openings

PARENT = "543909410bd54912a954fa200e38d8d01d8e310e7bad7a347ce03aa4b76a9504"
RECEIPT = "e8d9683eb9a87de00bf1a5a3e397ffa624d9ab581a5c7da66b602cdb98215a37"
ALLOCATION = "91c1af95f06d1395f81de89cd9d0aa59e64e5881c0a3e49e4c2aeaf0ccf95a03"
EXP = "exp-p3-s01-266"
REQUEST = Request(EXP, EXP + ":1", 1800, 24, 0)


def checked(path, expected):
    raw = path.read_bytes()
    if path.is_symlink() or digest(raw) != expected:
        raise ValueError("changed evidence")
    return json.loads(raw)


def select(folder):
    # Select the Phase 2 isolation baseline. B's gain vanished on omission
    # of one pair and G also changes architecture. Neither earns priority.
    parent = checked(folder / "parent.json", PARENT)
    receipt = checked(folder / "receipt.json", RECEIPT)
    if (receipt["failed"] is not False or receipt["checkpoint"] != PARENT
            or parent["source_id"] != "phase1-e04b-training" or parent["rows"] != 1000
            or parent["epoch"] != 1000 or parent["ancestry"]):
        raise ValueError("ineligible parent")
    return {k: parent[k] for k in ("source_id", "source_revision", "code_revision",
                                  "train_ids_sha256", "corpus_sha256", "plan_sha256")}


def allocate(prior):
    history = prior["history"]
    history["reserved"].extend(row for rows in prior["pools"].values() for row in rows)
    used = {opening_family(row) for key, rows in history.items() if key != "practice" for row in rows}

    def take(pool, family, count):
        choices = [opening(s) for s in reversed(seeds(pool)) if opening(s)["family"] == family
                   and opening(s)["geometry_sha256"] not in used][:count]
        if len(choices) != count:
            raise ValueError("catalogue exhausted")
        used.update(case["geometry_sha256"] for case in choices)
        return [case["seed"] for case in choices]

    groups = dict(train=take("training", "vanguard", 4), held=take("training", "back_line", 2))
    for pool, count in (("development", 1), ("diagnostic", 1), ("selection", 6), ("v22", 1)):
        groups[pool] = take("validation", "deep_wing", count) + take("validation", "midfield", count)
    from phase1_demos import check_independent
    for snapshot in history["practice"]:
        check_independent(snapshot, [dict(opening(s)["initial"], arena_metadata=dict(scenario_seed=s))
                                     for ids in groups.values() for s in ids])
    pools = dict(training=groups["train"] + groups["held"],
                 **{key: groups[key] for key in ("development", "diagnostic", "selection", "v22")})
    reserve_openings({k: [opening(s)["initial"] for s in ids] for k, ids in pools.items()}, history)
    return groups


def propose(folder, revision, runtime, tickets, created):
    lineage = select(folder)
    groups = allocate(checked(folder / "allocation.json", ALLOCATION))
    plan = json.loads((ROOT / "docs/ai/research-plan.json").read_text())["record"]
    source, fixture = "s01-selfplay", "s01-back-line"
    registry = dict(datasets=[dict(source_id=source, pool="development", training=True, seeds=groups["train"]),
                              dict(source_id=fixture, pool="development", seeds=groups["held"])])
    plan.update(experiment_id=EXP, created_at=created,
                hypothesis="A C0 child can better predict search choices on unseen Back-line starts.",
                controlled_change="Fit the proposal alone to its parent's replayed joint decisions.",
                next_decision="Require net joint gains for both factions and lower NLL on both openings. No strength claim.",
                data_sources=[dict(source_id=source, role="self_play_training"),
                              dict(source_id=fixture, role="familiar_evaluation")])
    plan["pipeline"].update(started_at=created, training_source_ids=[source])
    frozen = plan["frozen_conditions"]
    frozen.update(code_revision="git:" + revision, rules_version=revision,
                  phase="training", generation=1, fixture_or_seed_source=fixture,
                  budget=dict(games=REQUEST.games, compute_seconds=REQUEST.seconds, usd=0),
                  challenger=dict(kind="neural", identifier="C0-A", configuration="Sentinel Expert both seats",
                                  model_or_checkpoint="sha256:" + PARENT),
                  protocol=dict(isolation=dict(
                      allocation_sha256=digest(encode(groups)), historical_overlap=0,
                      symmetry="tactical_reservations.reserve_openings, dihedral geometry",
                      train="Vanguard", held="Back-line", selection="Deep Wing and Midfield",
                      checked_pools=list(groups)), ticket_hashes=tickets, lineage=lineage, runtime=runtime,
                                receipt=RECEIPT, history=ALLOCATION, pools=groups,
                                target="Replay legal joint choices. Exclude interrupted or tied refinement, require parent comparison. No visits",
                                labels="seat score 1/0/0.5, stop on any 60-turn cap, deduplicate C0 features and reject conflicting labels",
                                optimizer="SGD", rate=0.01, updates=32, batch=16, sampler_seed=266,
                                min_disagreements=2,
                                guard="Require two unique disagreements per side on every opening and 16 train rows",
                                evaluation="Require independent two-sweep decoder parity with Godot parent and "
                                "net exact joint hits gained for each faction on each held geometry plus lower "
                                "conditional actor NLL per geometry. Feasibility only, fixed replies and value. "
                                "Later paired parent matches on selection only, swap factions, report caps, "
                                "timing and uncertainty by opening before any creator test."))
    frozen["execution"]["decision_time_budget_ms"] = 5000
    check_pools(plan, registry, "diagnosis")
    validate_dispatch(plan, REQUEST)
    return dict(records=[plan], registry=registry, scope="v2-training")
