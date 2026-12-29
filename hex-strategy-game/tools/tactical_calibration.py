"""One supervised development pair at a time. Scheduling and metering belong to the controller."""
from collections import Counter
import math
import hashlib
import json
import time
import platform
import re
import subprocess

from economy_transfer import CAP, SIDES
from full_game_dev import digest
from handwritten_arena import PROJECT, clean_revision
from sentinel_screen import ARMS, roster
from tactical_openings import TacticalPairs, reserve


def freeze(revision, hardware, engine, seeds, seconds_cap):
    seeds = list(seeds)
    if (not re.fullmatch("[0-9a-f]{40}", revision) or not hardware or not engine.startswith("4.6.")
            or not seeds or 20001 in seeds or type(seconds_cap) is not int or not 1 <= seconds_cap <= 3600):
        raise ValueError("expected clean local 4.6 build, unexposed validation seeds and bounded time")
    openings = reserve([], seeds)
    return dict(version=1, purpose="development_calibration", rules_version=revision, code_revision=revision,
                suite=TacticalPairs.identity.copy(), roster=roster()["terran"], max_turns=CAP,
                hardware=hardware, engine=engine, worker_count=1, incremental_usd=0,
                seeds=seeds, openings_sha256=digest(openings), game_cap=2 * len(seeds),
                seconds_cap=seconds_cap, timing="monotonic wall seconds including replay and example export")


def preflight(godot, seeds, seconds_cap):
    hardware = platform.platform() + " " + platform.processor()
    if platform.system() == "Darwin":
        hardware += " " + subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    engine = subprocess.check_output([godot, "--version"], text=True, timeout=5).strip()
    return freeze(clean_revision(), hardware, engine, seeds, seconds_cap)


def _scores(games, sentinel):
    def faction(game):
        side = game["sentinel"]
        return side if sentinel else SIDES[1 - SIDES.index(side)]

    def counts(rows):
        caps = sum(g["reason"] == "turn_limit" for g in rows)
        resolved = len(rows) - caps
        draws = sum(not g["winner"] for g in rows) - caps
        wins = sum(g["winner"] == faction(g) for g in rows)
        points = wins + .5 * draws
        return dict(wins=wins, draws=draws, losses=resolved-wins-draws, caps=caps,
                    score=points/resolved if resolved else None,
                    caps_as_losses=points/len(rows) if rows else None,
                    terminations=dict(Counter(g["reason"] for g in rows)))

    return dict(overall=counts(games), **{s: counts([g for g in games if faction(g) == s]) for s in SIDES})


def summarize(plan, attempts):
    """Aggregate compact, verified pair receipts. Failed pairs yield no examples or outcomes."""
    pending = set(plan["seeds"])
    games, failures = [], {}
    seconds = 0
    for attempt in attempts:
        seed, elapsed = attempt["seed"], attempt["elapsed_seconds"]
        if seed not in pending or not math.isfinite(elapsed) or elapsed <= 0:
            raise ValueError("duplicate or unplanned pair, or missing worker time")
        pending.remove(seed)
        seconds += elapsed
        if attempt["failure"]:
            failures[seed] = attempt["failure"]
        else:
            if [g["sentinel"] for g in attempt["games"]] != list(SIDES):
                raise ValueError("missing matched games")
            games.extend(attempt["games"])
    hours = seconds / 3600
    usable = sum(g["usable_examples"] for g in games)
    return dict(plan_sha256=digest(plan), pending=sorted(pending), failures=failures,
                game_charges=2*len(attempts), games=len(games), usable_examples=usable, training_rows=0,
                elapsed_seconds=seconds, worker_hours=hours, incremental_usd=0,
                example_export_seconds=sum(a["example_export_seconds"] for a in attempts if not a["failure"]),
                simulation_seconds=sum(g["simulation_usec"] for g in games)/1e6,
                planning_seconds=sum(g["planning_ms"] for g in games)/1000,
                games_per_worker_hour=len(games)/hours if hours else None,
                usable_examples_per_worker_hour=usable/hours if hours else None,
                **{arm: _scores(games, arm == ARMS[1]) for arm in ARMS})


def run_pair(plan, seed, folder, godot, remaining_seconds, *, authorized=False):
    if authorized is not True:
        raise PermissionError("controller admission and separate calibration approval required")
    return _run(plan, seed, folder, godot, remaining_seconds, fixture=False)


def fixture_plan():
    return dict(purpose="fixture", seeds=[20001], max_turns=1, seconds_cap=45, code_revision="fixture",
                suite=TacticalPairs.fixture_identity, roster=roster()["terran"])


def rehearse(folder, godot):
    plan = fixture_plan()
    return plan, _run(plan, 20001, folder, godot, 45, fixture=True)


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _extract(plan, seed, folder, fixture):
    path = folder / ("rehearse.json" if fixture else "play.json")
    pair = json.loads(path.read_bytes())
    expected = dict(suite=plan["suite"], roster=plan["roster"], cap=plan["max_turns"],
                    **reserve([], [seed])[0])
    if digest({k: v for k, v in pair.items() if k != "games"}) != digest(expected):
        raise ValueError("pair differs from frozen plan")
    games, examples = [], []
    for sentinel, game in zip(SIDES, pair["games"], strict=True):
        if game["challenger_group"] != sentinel:
            raise ValueError("incorrect Sentinel faction")
        history = game["history"]
        start = len(examples)
        for turn in history:
            for side in SIDES:
                if turn["work"][side]["root_simulations"] > 0:
                    examples.append(dict(pool="validation", seed=seed, sentinel=sentinel, turn=turn["turn"],
                                         faction=side, observation=turn["views"][side],
                                         orders=turn[side + "_actions"]))
        games.append(dict(sentinel=sentinel, winner=game["winner_group"], reason=game["termination_reason"],
                          turns=len(history), usable_examples=len(examples)-start,
                          simulation_usec=sum(t["simulation_usec"] for t in history),
                          planning_ms=sum(sum(t["decision_times_ms"].values()) for t in history)))
    rows = b"".join((json.dumps(row, sort_keys=True, allow_nan=False)+"\n").encode() for row in examples)
    return dict(games=games, source_sha256=_hash(path), examples_sha256=hashlib.sha256(rows).hexdigest()), rows


def _run(plan, seed, folder, godot, seconds, *, fixture):
    started = time.monotonic()
    if (not folder.is_absolute() or folder.resolve().is_relative_to(PROJECT.parent)
            or seed not in plan["seeds"] or not 0 < seconds <= plan["seconds_cap"]):
        raise ValueError("expected private folder, reserved seed and remaining allocation")
    folder.mkdir(mode=0o700)
    attempt = dict(seed=seed, plan_sha256=digest(plan), games=[], failure=None)
    try:
        suite = TacticalPairs()
        if fixture:
            suite.rehearse(folder, godot, seed)
        else:
            if digest(preflight(godot, plan["seeds"], plan["seconds_cap"])) != digest(plan):
                raise ValueError("calibration conditions changed")
            with (folder / "process.log").open("x") as log:
                suite.play_pair(folder, godot, plan["code_revision"], seed, started+seconds-time.monotonic(), log)
            if clean_revision() != plan["code_revision"]:
                raise ValueError("source changed during play")
        export_start = time.monotonic()
        metrics, rows = _extract(plan, seed, folder, fixture)
        (folder / "validation.jsonl").write_bytes(rows)
        if time.monotonic() >= started+seconds:
            raise TimeoutError("calibration time exhausted")
        attempt.update(metrics, example_export_seconds=time.monotonic() - export_start)
    except BaseException as error:
        attempt["failure"] = type(error).__name__
        raise
    finally:
        attempt["elapsed_seconds"] = time.monotonic()-started
        with (folder / "attempt.json").open("x") as stream:
            json.dump(attempt, stream, allow_nan=False)
    return attempt


def _read(plan, folder):
    attempt = json.loads((folder / "attempt.json").read_bytes())
    if attempt["plan_sha256"] != digest(plan) or attempt["seed"] not in plan["seeds"]:
        raise ValueError("receipt differs from plan")
    if not attempt["failure"]:
        metrics, rows = _extract(plan, attempt["seed"], folder, plan["purpose"] == "fixture")
        if (any(metrics[k] != attempt[k] for k in metrics)
                or rows != (folder / "validation.jsonl").read_bytes()):
            raise ValueError("saved game or examples changed")
    return attempt


def report(plan, folders):
    return summarize(plan, [_read(plan, folder) for folder in folders])


def verify_pair(plan, folder, godot, remaining_seconds):
    attempt = _read(plan, folder)
    if attempt["failure"]:
        raise ValueError("failed pair cannot establish outcomes")
    fixture = plan["purpose"] == "fixture"
    if not fixture and digest(preflight(godot, plan["seeds"], plan["seconds_cap"])) != digest(plan):
        raise ValueError("calibration conditions changed")
    with (folder / "audit.log").open("a") as log:
        TacticalPairs().replay_saved(folder, godot, plan["code_revision"], remaining_seconds, log, fixture=fixture)
    return attempt
