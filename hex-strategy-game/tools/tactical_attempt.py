"""One bounded tactical pair and its private success or failure receipt."""
import hashlib
import json
import time

from full_game_dev import digest
from handwritten_arena import PROJECT, clean_revision


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_attempt(plan, seed, folder, godot, seconds, *, fixture, suite, check, export=None):
    start = time.monotonic()
    if (not folder.is_absolute() or folder.resolve().is_relative_to(PROJECT.parent)
            or seed not in plan["seeds"] or not 0 < seconds <= plan["seconds_cap"]):
        raise ValueError("expected private folder, reserved seed and remaining allocation")
    folder.mkdir(mode=0o700)
    attempt = dict(seed=seed, plan_sha256=digest(plan), failure=None)
    try:
        if fixture:
            suite.rehearse(folder, godot, seed, remaining_seconds=start+seconds-time.monotonic())
        else:
            check(plan, godot)
            with (folder / "process.log").open("x") as log:
                suite.play_pair(folder, godot, plan["code_revision"], seed, start+seconds-time.monotonic(), log)
            if clean_revision() != plan["code_revision"]:
                raise ValueError("source changed during pair")
        if export:
            attempt.update(export(plan, seed, folder, fixture))
        else:
            attempt["source_sha256"] = file_hash(folder / ("rehearse.json" if fixture else "play.json"))
        if time.monotonic() >= start + seconds:
            raise TimeoutError("pair time exhausted")
    except BaseException as error:
        attempt["failure"] = type(error).__name__
        raise
    finally:
        attempt["elapsed_seconds"] = time.monotonic() - start
        with (folder / "attempt.json").open("x") as stream:
            json.dump(attempt, stream, allow_nan=False)
    return attempt


def read_attempt(plan, folder):
    attempt = json.loads((folder / "attempt.json").read_bytes())
    if attempt["plan_sha256"] != digest(plan) or attempt["seed"] not in plan["seeds"]:
        raise ValueError("receipt differs from plan")
    return attempt
