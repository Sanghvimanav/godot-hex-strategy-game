"""Versioned synthetic P1 plans. No dispatch or lifecycle transition."""
import hashlib
import json
from pathlib import Path

from proposal_budget import Deadline
from experiment_records import validate_record
from handwritten_arena import clean_revision
from proposal_refit import FEATURE_ORDER
from sentinel_screen import roster


def planned(question, *, hypothesis, change, representation, controls):
    """Build on clean HEAD. The template date is stable across regenerations."""
    if question not in ("R01", "R02", "R03", "R04"):
        raise ValueError("unknown P1 comparison")
    revision = clean_revision()
    created = "2026-12-28T00:00:00Z"
    sentinel = roster()["terran"]["vanguard_sentinel"]
    model = dict(history=0, dataset="synthetic_corpus_v1", split="train-10201-holdout-10203",
                 schedule="1 epoch", runtime="cpu", search="two-pass")
    model.update(representation, question_id=question)
    conditions = dict(
        phase="synthetic", code_revision="git:" + revision, rules_version=revision, fixture_or_seed_source="synthetic_corpus_v1",
        seeds=[10201, 10203, 20001], train=10201, holdout=10203, fit_seed=225, epochs=1,
        fixture=dict(seed=20001, turns=1, seats=["terran", "zerg"], decoder_sweeps=2),
        sample=dict(supervised=8, distinct=4, train=2, holdout=2),
        limits=dict(incremental_usd=0, fit_seconds=30, rehearsal_seconds=45, measured_games=0),
        stop="Abort on provenance, parity, control or budget failure. Never score incomplete pairs or fixture caps.",
        challenger=dict(kind="proposal", identifier=model["family"], model_or_checkpoint="synthetic",
                        configuration=question),
        handwritten_evaluator=dict(identifier="vanguard_sentinel", configuration=json.dumps(sentinel, sort_keys=True)),
        execution=dict(runner_type="local", hardware="cpu", worker_count=1, decision_time_budget_ms=5000),
        representation=model, controls=controls)
    return validate_record(dict(
        record_schema_version=1, experiment_id=f"exp-v22a-{question.lower()}-fixture-v1-{revision}",
        created_at=created, status="planned", hypothesis=hypothesis, controlled_change=change,
        links=[f"https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/{n}" for n in (225, 245)],
        frozen_conditions=conditions, data_sources=[], raw_evidence=[], measurements=[], amendments=[],
        pipeline=dict(started_at=created, candidate_pipeline_elapsed_seconds=None,
                      final_evaluation_elapsed_seconds=None, total_experiment_elapsed_seconds=None, cycles=[]),
        authorship=dict(hypothesis="agent", interpretation="agent", next_decision="agent"),
        interpretation="Pending. Synthetic check only.",
        next_decision="Require separate activation and a new linked measured record.",
        evidence_quality="not_yet_measured",
        promotion_gate=dict(gate_version="phase-1-v1", state="not_assessed", snapshot=dict(fixture="synthetic"))))


def validate(record, expected):
    """Compare to the independently regenerated plan, including JSON types."""
    if json.dumps(record, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
        raise ValueError("synthetic plan changed")
    return validate_record(record)


def r01_plan():
    return planned("R01", hypothesis="Removing repeated examples can change linear predictions and team orders.",
                   change="Compare uniform A to a multiplicity-weighted refit. Epoch 3 is context only.",
                   representation=dict(family="A", features=list(FEATURE_ORDER), parameters=19,
                                       design_parent="Epoch 3", weight_parent=None, optimizer="full_batch_sgd",
                                       objective="conditional_cross_entropy"),
                   controls=dict(initialization="zeros", learning_rate=.25, updates=1,
                                 multiplicities=[2, 2], reference="synthetic epoch 3", issue=250))


def validate_corpus(corpus, frozen):
    """Check the replay-audited fixture against the frozen P1 sample."""
    from tactical_openings import opening

    manifest = corpus.manifest
    counts = {split: [manifest["multiplicities"][key] for key in ids]
              for split, ids in manifest["splits"].items()}
    if (manifest["supervised"] != 8 or manifest["distinct"] != 4 or manifest["conflicts"]
            or counts != {"train": [2, 2], "holdout": [2, 2]}
            or manifest["groups"] != {opening(frozen[s])["geometry_sha256"]: s for s in counts}
            or any(source["rules_version"] != frozen["rules_version"] for source in manifest["sources"])):
        raise ValueError("expected audited synthetic splits and multiplicities")
    return counts


def rehearse_r01(record, godot, folder, corpus):
    """Check the pipeline on synthetic_corpus only. Keep outputs in a temporary folder."""
    from proposal_parity import check
    from proposal_refit import compare, differences, fit, replay

    frozen = validate(record, r01_plan())["frozen_conditions"]
    counts = validate_corpus(corpus, frozen)

    # An immutable, deliberately different Epoch 3 stand-in. Never load pilot data.
    raw = json.dumps(dict(format="tactical_orders_v1", weights=[2] + [0]*18, epoch=3,
                          rows=4, source_id="fixture", datasets={"fixture": {}},
                          plan_sha256="f"*64, parent=None, ancestry=[])).encode()
    path = Path(folder) / "synthetic-reference.json"
    with path.open("xb") as stream:
        stream.write(raw)
    reference = dict(path=str(path), sha256=hashlib.sha256(raw).hexdigest())
    options = dict(seed=frozen["fit_seed"], epochs=frozen["epochs"],
                   remaining_seconds=frozen["limits"]["fit_seconds"])
    control, repeated = (fit(corpus, path.parent / name, repeat=repeat, **options)[-1]
                         for name, repeat in (("A", False), ("repeated", True)))
    seconds = frozen["limits"]["rehearsal_seconds"]
    parity = {}
    historical = compare(godot, folder, control, reference, parity=parity, rehearsal_seconds=seconds)
    left = {side: seat["control"] for side, seat in historical["seats"].items()}
    budget = Deadline(seconds)
    parity["repeated"] = check(godot, repeated, budget=budget)
    right = replay(godot, path.parent / "repeated-replay", repeated, budget=budget)
    validate(record, r01_plan())
    return dict(audit=counts, corpus_sha256=corpus.sha256, A=control, repeated=repeated, parity=parity,
                historical=historical, matched=differences(left, right))
