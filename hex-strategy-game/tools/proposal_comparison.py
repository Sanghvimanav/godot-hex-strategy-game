"""Opt-in matched Sentinel proposal ablation. Dispatch and accounting belong to the operator."""
import hashlib
import json
import math
import time
from pathlib import Path

from full_game_dev import digest
from handwritten_arena import PROJECT, clean_revision
import tactical_calibration as calibration
from sentinel_screen import roster
from tactical_openings import TacticalPairs, reserve


class _Comparison(TacticalPairs):
    profiles = ("vanguard_sentinel", "learned")
    identity = dict(TacticalPairs.identity, map_profile="proposal_comparison_v1")
    fixture_identity = dict(identity, map_profile="proposal_comparison_fixture")

    def __init__(self, checkpoint):
        self.checkpoint = checkpoint

    def _case(self, seed):
        return reserve([], [seed])[0]

    def _request(self, seed):
        self._case(seed)
        return dict(super()._request(seed), checkpoint=self.checkpoint)

    def _roster(self):
        control = roster()["terran"]["vanguard_sentinel"]
        learned = dict(control, settings=dict(control["settings"], proposal_checkpoint=self.checkpoint))
        return dict(vanguard_sentinel=control, learned=learned)


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preflight(godot, seeds, seconds_cap, checkpoint):
    seeds = list(seeds)
    if {20001, 20201, 20202}.intersection(seeds):
        raise ValueError("exposed validation seed")
    reserve([], seeds)
    path = Path(checkpoint["path"])
    if (not path.is_absolute() or not path.is_file() or path.stat().st_size > 1048576
            or path.resolve().is_relative_to(PROJECT.parent) or _hash(path) != checkpoint["sha256"]):
        raise ValueError("expected retained checkpoint and matching digest")
    suite = _Comparison(checkpoint)
    plan = calibration.preflight(godot, seeds, seconds_cap)
    return dict(plan, purpose="proposal_comparison", checkpoint=checkpoint, roster=suite._roster(),
                suite=suite.identity, timing="wall seconds including matched control searches and replay")


def _check(plan, godot):
    if digest(preflight(godot, plan["seeds"], plan["seconds_cap"], plan["checkpoint"])) != digest(plan):
        raise ValueError("comparison conditions changed")


def run_pair(plan, seed, folder, godot, remaining_seconds, *, authorized=False):
    if authorized is not True:
        raise PermissionError("separate activation and operator admission required")
    return _run(plan, seed, folder, godot, remaining_seconds, fixture=False)


def rehearse(folder, godot, checkpoint):
    suite = _Comparison(checkpoint)
    plan = dict(purpose="fixture", checkpoint=checkpoint, code_revision="fixture", seeds=[20001],
                suite=suite.fixture_identity, roster=suite._roster(), max_turns=1, seconds_cap=45)
    return plan, _run(plan, 20001, folder, godot, 45, fixture=True)


def _run(plan, seed, folder, godot, seconds, *, fixture):
    start = time.monotonic()
    if (not folder.is_absolute() or folder.resolve().is_relative_to(PROJECT.parent)
            or seed not in plan["seeds"] or not 0 < seconds <= plan["seconds_cap"]):
        raise ValueError("expected private folder, reserved seed and remaining allocation")
    folder.mkdir(mode=0o700)
    attempt = dict(seed=seed, plan_sha256=digest(plan), failure=None)
    try:
        suite = _Comparison(plan["checkpoint"])
        if fixture:
            suite.rehearse(folder, godot, seed)
        else:
            _check(plan, godot)
            with (folder / "process.log").open("x") as log:
                suite.play_pair(folder, godot, plan["code_revision"], seed, start+seconds-time.monotonic(), log)
            if clean_revision() != plan["code_revision"]:
                raise ValueError("source changed during comparison")
        attempt["source_sha256"] = _hash(folder / ("rehearse.json" if fixture else "play.json"))
        if time.monotonic() >= start + seconds:
            raise TimeoutError("comparison time exhausted")
    except BaseException as error:
        attempt["failure"] = type(error).__name__
        raise
    finally:
        attempt["elapsed_seconds"] = time.monotonic() - start
        with (folder / "attempt.json").open("x") as stream:
            json.dump(attempt, stream, allow_nan=False)
    return attempt


def _read(plan, folder):
    attempt = json.loads((folder / "attempt.json").read_bytes())
    if attempt["plan_sha256"] != digest(plan) or attempt["seed"] not in plan["seeds"]:
        raise ValueError("receipt differs from plan")
    if attempt["failure"]:
        return attempt, None
    raw = (folder / ("rehearse.json" if plan["purpose"] == "fixture" else "play.json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != attempt["source_sha256"]:
        raise ValueError("saved comparison changed")
    pair = json.loads(raw)
    expected = dict(suite=plan["suite"], roster=plan["roster"], cap=plan["max_turns"],
                    **reserve([], [attempt["seed"]])[0])
    if digest({k: v for k, v in pair.items() if k != "games"}) != digest(expected):
        raise ValueError("comparison differs from plan")
    return attempt, pair


def verify_pair(plan, folder, godot, remaining_seconds):
    deadline = time.monotonic() + remaining_seconds
    attempt, pair = _read(plan, folder)
    if pair is None:
        raise ValueError("failed comparison")
    fixture = plan["purpose"] == "fixture"
    if not fixture:
        _check(plan, godot)
    with (folder / "audit.log").open("a") as log:
        _Comparison(plan["checkpoint"]).replay_saved(folder, godot, plan["code_revision"],
                                                      deadline-time.monotonic(), log, fixture=fixture)
    return attempt


def _orders(actions):
    # Array order is incidental to a simultaneous submission.
    return digest(sorted(actions, key=lambda a: a["unit_id"]))


def _game(seed, game, side, timings):
    if game["challenger_group"] != side:
        raise ValueError("incorrect faction swap")
    other = game["champion_group"]
    row = dict(seed=seed, sentinel=side, winner=game["winner_group"], reason=game["termination_reason"],
               paired_decisions=len(game["history"]), replacements=0, candidate_changes=0,
               order_changes=0, learned_selected=0, first_change=None)
    for turn in game["history"]:
        timings["learned"].append(turn["decision_times_ms"][side])
        timings["control"].append(turn["decision_times_ms"][other])
        live = {_orders(p["actions"]) for p in turn["proposals"][side]["plans"]}
        baseline = {_orders(actions) for actions in turn["control"]["candidates"]}
        submitted = _orders(turn[side + "_actions"])
        row["candidate_changes"] += live != baseline
        row["replacements"] += turn["learned"]["replaced"]
        row["learned_selected"] += submitted == _orders(turn["learned"]["actions"])
        if submitted != _orders(turn["control"]["actions"]):
            row["order_changes"] += 1
            if row["first_change"] is None:
                row["first_change"] = turn["turn"]
    return row


def _timing(samples):
    return dict(decisions=len(samples), total_ms=sum(samples), maximum_ms=max(samples, default=None),
                p95_ms=sorted(samples)[math.ceil(.95 * len(samples))-1] if samples else None)


def report(plan, folders):
    pending = set(plan["seeds"])
    failures, games = {}, []
    timings = dict(control=[], learned=[])
    elapsed = 0
    for folder in folders:
        attempt, pair = _read(plan, folder)
        seed = attempt["seed"]
        seconds = attempt["elapsed_seconds"]
        if seed not in pending or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("duplicate pair or missing worker time")
        pending.remove(seed)
        elapsed += seconds
        if pair is None:
            failures[seed] = attempt["failure"]
        else:
            for game, side in zip(pair["games"], calibration.SIDES, strict=True):
                games.append(_game(seed, game, side, timings))
    counts = {key: sum(g[key] for g in games)
              for key in ("paired_decisions", "replacements", "candidate_changes", "order_changes", "learned_selected")}
    if plan["purpose"] == "fixture" or failures or pending or elapsed > plan["seconds_cap"]:
        verdict, why = "inconclusive", "Fixture, incomplete sample or exceeded allocation."
    elif counts["order_changes"]:
        verdict, why = "observed", "At least one matched search changed orders. Strength remains untested statistically."
    elif counts["candidate_changes"]:
        verdict, why = "negative", "Candidate sets changed but search selected the same orders throughout."
    else:
        verdict, why = "negative", "No distinct candidate set or selected orders on these observations."
    return dict(plan_sha256=digest(plan), checkpoint_sha256=plan["checkpoint"]["sha256"],
                game_charges=len(games)+2*len(failures), games=len(games), failures=failures,
                elapsed_seconds=elapsed, pending=sorted(pending), training_rows=0, incremental_usd=0,
                learned=calibration._scores(games, True), control=calibration._scores(games, False),
                timing={k: _timing(v) for k, v in timings.items()}, by_game=games,
                verdict=verdict, explanation=why, **counts)
