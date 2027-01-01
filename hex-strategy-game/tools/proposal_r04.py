"""Synthetic matched proposal-slot ablation. Never schedule measured games."""
import hashlib
from itertools import product
import json
from pathlib import Path
import re

from proposal_budget import Deadline
from full_game_dev import FACTIONS, digest
from proposal_comparison import rehearse, team_digest, verify_pair
from proposal_dry_run import planned, validate
from proposal_parity import check
from proposal_r02 import paired_probes, validate_probes
from proposal_r03 import arm_settings, fit_arms
from sentinel_screen import roster


def _validate_slot_history(history, run, controls, start, applied):
    if not isinstance(applied, list) or len(applied) != len(history):
        raise ValueError("missing or extra applied turns")
    state = start
    for number, turn in enumerate(history, 1):
        after = turn.get("after") if isinstance(turn, dict) else None
        if not isinstance(after, str) or not re.fullmatch("[0-9a-f]{64}", after):
            raise ValueError("missing synthetic state digest")
        record = applied[number - 1]
        decision = record.get("decision_sha256") if isinstance(record, dict) else None
        if not isinstance(decision, str) or not re.fullmatch("[0-9a-f]{64}", decision):
            raise ValueError("missing applied decision digest")
        transition = dict(run_id=run, turn=number, controls=controls, before=state,
                          decision_sha256=decision, after=after, terminal=number == len(history))
        if digest(record) != digest(transition):
            raise ValueError("unmatched applied transition")
        # Exact rows exclude embedded decision replays, including turn["control"].
        expected = dict(source="live", applied_sha256=digest(record), run_id=run,
                        turn=number, controls=controls,
                        before=state, after=after, terminal=number == len(history))
        if digest(turn) != digest(expected):
            raise ValueError(f"mixed or inconsistent evidence in {run} turn {number}")
        state = after


def validate_synthetic_slot_games(games, *, seed, opening, checkpoints, applied_by_run=None):
    """Match histories to separate synthetic applied turns, without simulating play.

    The fixture supplies independent records keyed by run. This checks consistency,
    not the authenticity of either input.
    """
    if not isinstance(applied_by_run, dict):
        raise ValueError("missing applied turns")
    if (type(seed) is not int or not isinstance(opening, dict) or not opening
            or not isinstance(games, list) or not isinstance(checkpoints, dict)
            or checkpoints.keys() != arm_settings().keys()
            or any(not isinstance(v, str) or not re.fullmatch("[0-9a-f]{64}", v)
                   for v in checkpoints.values())
            or len(set(checkpoints.values())) != len(checkpoints)):
        raise ValueError("invalid synthetic opening, games or checkpoint identities")

    start = digest(opening)
    sentinel = roster()
    remaining = set(product(checkpoints, FACTIONS, ("enabled", "disabled")))
    runs = set()
    for game in games:
        if not isinstance(game, dict):
            raise ValueError("expected synthetic game")
        key = (game.get("model"), game.get("challenger_group"), game.get("slot"))
        if not all(isinstance(part, str) for part in key) or key not in remaining:
            raise ValueError("unexpected or duplicate slot game")
        remaining.remove(key)
        model, side, slot = key
        run = game.get("run_id")
        if not isinstance(run, str) or not run.strip() or run in runs:
            raise ValueError("missing or reused game identity")
        runs.add(run)

        other, = (faction for faction in FACTIONS if faction != side)
        planner = sentinel[side]["vanguard_sentinel"]
        controls = dict(model=model, slot=slot, challenger_group=side, champion_group=other,
                        checkpoint_sha256=checkpoints[model], planner_sha256=digest(planner),
                        opponent_sha256=digest(sentinel[other]["vanguard_sentinel"]),
                        budget_ms=planner["identity"]["deadline_ms"],
                        proposal_sha256=checkpoints[model] if slot == "enabled" else None)
        header = game.copy()
        history = header.pop("history", None)
        if not isinstance(history, list) or not history:
            raise ValueError("missing game history")
        expected = dict(source="synthetic_live_game", run_id=run, model=model,
                        challenger_group=side, slot=slot, seed=seed, opening_sha256=start,
                        controls=controls, status="terminal", turns=len(history))
        if digest(header) != digest(expected):
            raise ValueError(f"unmatched whole-game controls in {run}")
        _validate_slot_history(history, run, controls, start, applied_by_run.get(run))
    if runs != applied_by_run.keys():
        raise ValueError("unmatched applied runs")
    if remaining:
        raise ValueError(f"missing slot games: {sorted(remaining)}")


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


def _decision(turn, side):
    learned, disabled = turn["learned"], turn["control"]
    submitted = turn[side + "_actions"]
    plans = turn["proposals"][side]["plans"]
    proposed = team_digest(learned["actions"])
    candidates = {team_digest(plan["actions"]) for plan in plans}
    matches = [plan for plan in plans if team_digest(plan["actions"]) == proposed]
    if not matches or learned["legal_count"] != len(turn["inputs"][side]["legal_actions"]):
        raise ValueError("missing proposal or incomplete legal alternatives")
    selected = team_digest(submitted) == proposed
    unchanged = team_digest(submitted) == team_digest(disabled["actions"])
    return dict(inputs_sha256=digest([turn["views"][side], turn["inputs"][side]]),
                legal_count=learned["legal_count"], proposal=learned, submitted=submitted,
                work=turn["work"][side], elapsed_ms=turn["decision_times_ms"][side], disabled=disabled,
                proposed=True, inserted=learned["replaced"], pruned=all(p["pruned"] for p in matches),
                candidate_change=candidates != set(map(team_digest, disabled["candidates"])),
                selected=selected, direct=selected and not unchanged, indirect=not selected and not unchanged,
                unchanged=unchanged, fallback=turn["work"][side]["completed_stage"] == 0)


def _replay(godot, folder, checkpoint, frozen, budget):
    parity = check(godot, checkpoint, budget=budget)
    plan, attempt = rehearse(folder, godot, checkpoint, budget=budget)
    verify_pair(plan, folder, godot, budget.remaining())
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
    validate_probes(enabled, disabled)
    effects = dict(beneficial=0, harmful=0, neutral=0, unresolved=0)
    pairs = {}
    unchanged = 0
    for fact, probe in enabled.items():
        pair = pairs[fact] = {}
        for phase in ("before", "after"):
            on, off = probe[phase], disabled[fact][phase]
            a, = on["selected"]
            b, = off["selected"]
            if team_digest(on["orders"]) == team_digest(off["orders"]):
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
        budget = Deadline(frozen["limits"]["rehearsal_seconds"])
        model = _replay(godot, Path(folder) / f"slot-{name}", checkpoints[name], frozen, budget)
        if models and any(row["inputs_sha256"] != models["A"]["seats"][side]["inputs_sha256"]
                          for side, row in model["seats"].items()):
            raise ValueError("unmatched replay observations or legal orders")
        model["diagnostics"] = _diagnostics(paired_probes(godot, checkpoints[name], budget=budget), disabled)
        budget.remaining()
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
