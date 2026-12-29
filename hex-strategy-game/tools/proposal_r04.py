"""Synthetic matched proposal-slot ablation. Never schedule measured games."""
import hashlib
import json
import time
from pathlib import Path

from full_game_dev import digest
from proposal_comparison import rehearse, verify_pair
from proposal_dry_run import planned, validate
from proposal_parity import check
from proposal_r02 import paired_probes
from proposal_r03 import arm_settings, fit_arms


def r04_plan():
    arms = arm_settings()
    return planned(
        "R04", hypothesis="Enabling the proposal slot can change submitted orders and improve tactical outcomes.",
        change="Toggle only the fitted model's proposal slot on the same Sentinel observation.",
        representation=dict(family="A/B/C0", weight_parent=None, objective="imitation"),
        controls=dict(issue=253, models=list(arms), arms=arms, slots=["enabled", "disabled"],
                      replay="matched observation and recorded search stage and deadline poll",
                      limit_scope="per fit and per model rehearsal",
                      diagnostics=dict(pairs=5, side="terran", reply="rest", turns=1, unfinished="unresolved")))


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


def _diagnostics(enabled, disabled):
    effects = dict(beneficial=0, harmful=0, neutral=0, unresolved=0)
    pairs = {}
    unchanged = 0
    for fact, probe in enabled.items():
        pair = pairs[fact] = {}
        for phase in ("before", "after"):
            on, off = probe[phase], disabled[fact][phase]
            if any(on[key] != off[key] for key in ("observation", "reply", "alternatives")):
                raise ValueError("unmatched diagnostic observation, reply or alternatives")
            a, = on["selected"]
            b, = off["selected"]
            if _orders(on["orders"]) == _orders(off["orders"]):
                if a != b:
                    raise ValueError("unchanged orders have different outcomes")
                effect = "unchanged"
                unchanged += 1
            else:
                if not a["termination_reason"] or not b["termination_reason"]:
                    effect = "unresolved"
                else:
                    score = {"terran": 1, "": 0, "zerg": -1}
                    delta = score[a["winner"]] - score[b["winner"]]
                    effect = "beneficial" if delta > 0 else "harmful" if delta < 0 else "neutral"
                effects[effect] += 1
            pair[phase] = dict(enabled=on["orders"], disabled=off["orders"], outcomes=[a, b],
                               effect=effect, score=on["proposal"]["score"], reply=on["reply"])
        if probe["score_changed"] and all(pair[k]["effect"] == "unchanged" for k in ("before", "after")):
            pair["score_only"] = ("changed proposal, same submissions as control" if probe["prediction_changed"]
                                  else "same proposal and submissions as control")
    changed = sum(effects.values())
    return dict(decisions=changed + unchanged, changed=changed, unchanged=unchanged, effects=effects, pairs=pairs)


def rehearse_r04(record, godot, folder, corpus):
    frozen = validate(record, r04_plan())["frozen_conditions"]
    checkpoints = fit_arms(frozen, folder, corpus)
    disabled = paired_probes(godot, None)
    models = {}
    for name in frozen["controls"]["models"]:
        start = time.monotonic()
        model = _replay(godot, Path(folder) / f"slot-{name}", checkpoints[name], frozen)
        if models and any(row["inputs_sha256"] != models["A"]["seats"][side]["inputs_sha256"]
                          for side, row in model["seats"].items()):
            raise ValueError("unmatched replay observations or legal orders")
        model["diagnostics"] = _diagnostics(paired_probes(godot, checkpoints[name]), disabled)
        if time.monotonic() - start > frozen["limits"]["rehearsal_seconds"]:
            raise TimeoutError(f"{name} slot rehearsal exceeded budget")
        models[name] = model
    validate(record, r04_plan())
    return dict(experiment_id=record["experiment_id"], record_sha256=digest(record),
                corpus_sha256=corpus.sha256, models=models)


def slot_references(root, record, rehearsal):
    """Resolve only the three fixture replays in a private simulation directory."""
    frozen = validate(record, r04_plan())["frozen_conditions"]
    names = frozen["controls"]["models"]
    if (rehearsal["experiment_id"] != record["experiment_id"] or rehearsal["record_sha256"] != digest(record)
            or set(rehearsal["models"]) != set(names)):
        raise ValueError("unmatched slot record")
    links = {}
    for name in names:
        model = rehearsal["models"][name]
        path = root / f"slot-{name}" / "rehearse.json"
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            raise ValueError("missing private replay")
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        if model["replay"] != dict(path=str(path), sha256=sha):
            raise ValueError("changed private replay")
        checkpoint = json.loads(raw)["roster"]["learned"]["settings"]["proposal_checkpoint"]
        if checkpoint["sha256"] != model["checkpoint_sha256"]:
            raise ValueError("unmatched replay checkpoint")
        links[name] = dict(checkpoint=checkpoint["sha256"], replay_sha256=sha)
    return links
