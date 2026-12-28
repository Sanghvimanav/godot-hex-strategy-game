"""Compare trusted summaries of verified development receipts. Never starts a game."""
import argparse
import fcntl
import json
import os
import re
import tempfile
from pathlib import Path

SEEDS = (710013, 710014, 710057, 710068, 710069, 710070)
SEATS = [(s, side) for s in SEEDS for side in ("terran", "zerg")]
RANK = {"win": 2, "draw": 1, "loss": 0}


GAME_FIELDS = {"scenario_seed", "challenger_group", "opening_sha256", "outcome",
               "status", "verified", "receipt_sha256"}


def hex_id(value, length=64):
    return isinstance(value, str) and len(value) == length and re.fullmatch("[0-9a-f]+", value)


def conditions(batch):
    if (not isinstance(batch, dict) or set(batch) != {"schema", "protected_set", "pool",
                                                     "policy_revision", "conditions", "games"}
            or type(batch["schema"]) is not int or batch["schema"] != 1
            or batch["protected_set"] != "track-a-v1" or batch["pool"] != "development"
            or not hex_id(batch["policy_revision"], 40) or not isinstance(batch["games"], list)):
        raise ValueError("expected track-a-v1 development batch with policy SHA")
    values = batch["conditions"]
    budgets = {"decision_time_budget_ms", "own", "replies"}
    if (not isinstance(values, dict)
            or set(values) != budgets | {"rules_version", "opponent", "opponent_revision"}
            or not hex_id(values["opponent_revision"], 40)
            or any(type(values[k]) is not int or values[k] < 1 for k in budgets)
            or any(not isinstance(values[k], str) or not values[k].strip()
                   for k in ("rules_version", "opponent"))):
        raise ValueError("invalid comparison conditions")
    return values


def index(batch, openings, receipts):
    errors, games = [], {}
    for game in batch["games"]:
        if (not isinstance(game, dict) or type(game.get("scenario_seed")) is not int
                or (game["scenario_seed"], game.get("challenger_group")) not in SEATS):
            errors.append("unexpected seat")
            continue
        key = seed, side = game["scenario_seed"], game["challenger_group"]
        label = f"{seed} {side}"
        receipt = game.get("receipt_sha256")
        opening = game.get("opening_sha256")
        if key in games:
            errors.append(f"{label}: duplicate")
            games[key] = None
            continue
        games[key] = None
        if (set(game) != GAME_FIELDS or game["verified"] is not True
                or game["status"] != "terminal" or game["outcome"] not in tuple(RANK)):
            errors.append(f"{label}: expected verified terminal outcome")
        elif not hex_id(receipt) or receipt in receipts:
            errors.append(f"{label}: invalid or duplicate receipt")
        elif not hex_id(opening) or openings.setdefault(seed, opening) != opening:
            errors.append(f"{label}: incompatible opening")
        else:
            receipts.add(receipt)
            games[key] = dict(game, policy_revision=batch["policy_revision"])
    errors.extend(f"{s} {side}: missing" for s, side in SEATS if (s, side) not in games)
    return games, errors


def high_water(history):
    if (not isinstance(history, dict) or set(history) != {"schema", "batches"}
            or type(history["schema"]) is not int or history["schema"] != 1
            or not isinstance(history["batches"], list) or not history["batches"]):
        raise ValueError("expected nonempty v1 history")
    frozen = conditions(history["batches"][0])
    best, openings, receipts = {}, {}, set()
    for previous in history["batches"]:
        if conditions(previous) != frozen:
            raise ValueError("inconsistent history conditions")
        results, errors = index(previous, openings, receipts)
        if errors:
            raise ValueError(f"invalid history: {errors}")
        for key, game in results.items():
            if key not in best or RANK[game["outcome"]] > RANK[best[key]["outcome"]]:
                best[key] = game

    return frozen, best, openings, receipts


def check(history, batch):
    frozen, best, openings, receipts = high_water(history)
    trial = conditions(batch)
    current, errors = index(batch, openings, receipts)
    changed = [k for k in frozen if frozen[k] != trial[k]]
    errors.extend(changed)
    seats = []
    for key in SEATS:
        verdict = "invalid"
        if not changed and current.get(key):
            delta = RANK[current[key]["outcome"]] - RANK[best[key]["outcome"]]
            verdict = "regression" if delta < 0 else "improved" if delta else "retained"
        seats.append(dict(scenario_seed=key[0], challenger_group=key[1], best=best[key],
                          current=current.get(key), verdict=verdict))
    passed = not errors and all(s["verdict"] != "regression" for s in seats)
    return dict(seats=seats, errors=errors, allow_progression=passed, conditions=trial,
                baseline_conditions=frozen, policy_revision=batch["policy_revision"],
                protected_set=batch["protected_set"], pool=batch["pool"], schema=1)


def read(path):
    def unique(fields):
        obj = dict(fields)
        if len(obj) != len(fields):
            raise ValueError("duplicate JSON key")
        return obj
    return json.loads(path.read_text(), object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "check", "record"])
    parser.add_argument("history", type=Path)
    parser.add_argument("batch", type=Path)
    args = parser.parse_args()
    batch = read(args.batch)
    path = args.history
    if args.action == "check":
        report = check(read(path), batch)
    else:
        with path.with_name(path.name + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.action == "init":
                if path.exists():
                    raise ValueError("history exists")
                history = dict(schema=1, batches=[])
                report = dict(allow_progression=False)
            else:
                history = read(path)
                report = check(history, batch)
                if report["errors"]:
                    print(json.dumps(report))
                    return 1
            history["batches"].append(batch)
            if args.action == "init":
                high_water(history)
            with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
                json.dump(history, out, indent=2)
                out.flush()
                os.fsync(out.fileno())
            os.replace(out.name, path)
    print(json.dumps(report))
    return 0 if args.action == "init" or report["allow_progression"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print(json.dumps(dict(allow_progression=False, errors=[str(error)])))
        raise SystemExit(2)
