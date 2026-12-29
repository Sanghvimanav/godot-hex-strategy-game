"""Synthetic matched proposal-slot ablation. Never schedule measured games."""
import hashlib
import json
from pathlib import Path

from full_game_dev import digest
from proposal_comparison import rehearse, verify_pair
from proposal_dry_run import planned, validate, validate_corpus
from proposal_parity import check
from proposal_r03 import arm_settings


def r04_plan():
    return planned(
        "R04", hypothesis="Enabling the proposal slot can change submitted orders and improve tactical outcomes.",
        change="Toggle only the fitted model's proposal slot on the same Sentinel observation.",
        representation=dict(family="A/B/C0", weight_parent=None, objective="imitation"),
        controls=dict(issue=253, models=list(arm_settings()), arms=arm_settings(), slots=["enabled", "disabled"],
                      replay="matched observation and recorded search stage and deadline poll",
                      diagnostics=dict(pairs=5, side="terran", reply="rest", turns=1)))


def _orders(actions):
    return digest(sorted(actions, key=lambda action: action["unit_id"]))


def _decision(turn, side):
    learned, disabled = turn["learned"], turn["control"]
    submitted = turn[side + "_actions"]
    plans = turn["proposals"][side]["plans"]
    proposed = _orders(learned["actions"])
    candidates = {_orders(plan["actions"]) for plan in plans}
    matches = [plan for plan in plans if _orders(plan["actions"]) == proposed]
    if not matches or learned["legal_count"] != len(turn["inputs"][side]["legal_actions"]):
        raise ValueError("missing proposal or incomplete legal alternatives")
    selected = _orders(submitted) == proposed
    unchanged = _orders(submitted) == _orders(disabled["actions"])
    return dict(inputs_sha256=digest([turn["views"][side], turn["inputs"][side]]),
                legal_count=learned["legal_count"], proposal=learned, submitted=submitted,
                work=turn["work"][side], elapsed_ms=turn["decision_times_ms"][side], disabled=disabled,
                proposed=True, inserted=learned["replaced"], pruned=all(p["pruned"] for p in matches),
                candidate_change=candidates != set(map(_orders, disabled["candidates"])),
                selected=selected, direct=selected and not unchanged, indirect=not selected and not unchanged,
                unchanged=unchanged, fallback=turn["work"][side]["completed_stage"] == 0)


def _replay(godot, folder, checkpoint, frozen):
    parity = check(godot, checkpoint)
    plan, attempt = rehearse(folder, godot, checkpoint)
    verify_pair(plan, folder, godot, frozen["limits"]["rehearsal_seconds"])
    path = folder / "rehearse.json"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != attempt["source_sha256"] or attempt["seed"] != frozen["fixture"]["seed"]:
        raise ValueError("replay changed")
    seats = {}
    for game in json.loads(raw)["games"]:
        turn, = game["history"]
        side = game["challenger_group"]
        seats[side] = _decision(turn, side)
    if set(seats) != set(frozen["fixture"]["seats"]):
        raise ValueError("incomplete swap")
    counts = dict(decisions=len(seats))
    for key in ("proposed", "inserted", "pruned", "candidate_change", "selected",
                "direct", "indirect", "unchanged", "fallback"):
        counts[key] = sum(row[key] for row in seats.values())
    return dict(checkpoint_sha256=checkpoint["sha256"], parity=parity, seats=seats, counts=counts,
                replay=dict(path=str(path), sha256=attempt["source_sha256"]), full_game_score=None)


def rehearse_r04(record, godot, folder, corpus):
    frozen = validate(record, r04_plan())["frozen_conditions"]
    from proposal_r03 import fit_arms

    validate_corpus(corpus, frozen)
    checkpoints = fit_arms(frozen, folder, corpus)
    models = {}
    for name in frozen["controls"]["models"]:
        model = _replay(godot, Path(folder) / f"slot-{name}", checkpoints[name], frozen)
        if models and any(row["inputs_sha256"] != models["A"]["seats"][side]["inputs_sha256"]
                          for side, row in model["seats"].items()):
            raise ValueError("unmatched replay observations or legal orders")
        models[name] = model
    validate(record, r04_plan())
    return dict(experiment_id=record["experiment_id"], corpus_sha256=corpus.sha256, models=models)
