"""Build sibling supervision solely from mirrored neural training exports."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

EXPORT = Path(__file__).resolve().parents[1] / "hex-strategy-game/tools/training_export.py"
SEATS = ("terran", "zerg")
POLICY = "neural_vs_handwritten"


def _pair(left, right):
    """The first different joint action must vary exactly one player's orders."""
    for turn in range(1, min(len(left), len(right))):
        if any(left[turn - 1][s]["state"] != right[turn - 1][s]["state"] for s in SEATS):
            raise ValueError("mirrored games disagree on the parent observation")
        a, b = left[turn], right[turn]
        first = a["terran"]["source"]["previous_orders"]
        second = b["terran"]["source"]["previous_orders"]
        changed = [seat for seat in SEATS if first[seat] != second[seat]]
        if not changed:
            continue
        if len(changed) != 1:
            return None
        seat = changed[0]
        worse, better = sorted((a[seat], b[seat]), key=lambda row: row["outcome"])
        if worse["outcome"] == better["outcome"] or worse["state"] == better["state"]:
            return None
        pair = dict(
            schema_version=1, pair_kind="outcome", weight=1, turn_index=turn,
            perspective_group=seat, opponent_group=better["opponent_group"],
            source={key: better["source"][key] for key in
                    ("training_export", "base_scenario_id", "scenario_seed", "data_policy")},
        )
        for side, row in (("better", better), ("worse", worse)):
            for key in ("game_id", "state", "outcome"):
                pair[f"{side}_{key}"] = row[key]
            pair[f"{side}_leaf_terminal"] = row["terminal"]
        return pair
    return None


def _jsonl(rows):
    return "".join(json.dumps(row, sort_keys=True, allow_nan=False) + "\n" for row in rows).encode()


# PureStateArenaSuite v4 chooses families by seed modulo this exact order.
FAMILIES = ("mixed_force", "hydra_crossfire", "medic_hold", "scout_kite",
            "worker_screen", "baneling_flank", "attrition", "fester_siege")
TURN_LIMITS = (10, 11, 11, 12, 12, 10, 13, 17)
SEED_STRIDE = 7919


def _opening(seed):
    index = seed % len(FAMILIES)
    return dict(scenario_seed=seed, base_scenario_id=FAMILIES[index], max_turns=TURN_LIMITS[index],
                arena_suite_version=4, variation_passes=1)


def _read_game(rows, receipt, seed, seat, game):
    opening = _opening(seed)
    family = opening["base_scenario_id"]
    handwritten = "zerg" if seat == "terran" else "terran"
    game_id = f"{family}-s{seed}-challenger-{seat}"
    turns = []
    winner = None
    while True:
        views = {}
        for group, opponent in (SEATS, SEATS[::-1]):
            row = next(rows, None)
            if row is None:
                raise ValueError("missing mirrored training rows")
            source = row["source"]
            if not turns and not views:
                rotation, variation = source.get("rotation_steps"), source.get("variation_seed")
                if (type(rotation) is not int or rotation not in range(6)
                        or type(variation) is not int or variation not in range(2**32)):
                    raise ValueError("invalid neural opening")
            expected = dict(
                opening, training_export=receipt, rotation_steps=rotation, variation_seed=variation,
                data_policy=POLICY, arena_preset="smoke", arena_profile="balanced",
                neural_group=seat, handwritten_group=handwritten,
                perspective_policy="neural" if group == seat else "handwritten",
                opponent_policy="neural" if opponent == seat else "handwritten",
            )
            if turns:
                expected["previous_orders"] = source.get("previous_orders")
            if (source != expected or row.get("scenario_id") != f"arena_{family}_s{seed}"
                    or len(turns) > opening["max_turns"]
                    or row["schema_version"] != 1 or row["target_kind"] != "terminal_value"
                    or row["game_id"] != game_id or row["turn_index"] != len(turns)
                    or row["perspective_group"] != group or row["opponent_group"] != opponent
                    or row["state"]["observer_group"] != group or type(row["terminal"]) is not bool):
                raise ValueError("invalid neural training source or observation")
            if winner is None:
                winner = row["winner"]
            if (winner not in ("", *SEATS) or row["winner"] != winner
                    or row["outcome"] != (0 if not winner else 1 if group == winner else -1)):
                raise ValueError("inconsistent training outcome")
            if turns:
                orders = source["previous_orders"]
                if set(orders) != set(SEATS) or any(not re.fullmatch("[0-9a-f]{64}", h) for h in orders.values()):
                    raise ValueError("missing order fingerprints")
            views[group] = row
        a, b = views.values()
        if (a["terminal"] != b["terminal"]
                or a["source"].get("previous_orders") != b["source"].get("previous_orders")):
            raise ValueError("inconsistent perspectives")
        turns.append(views)
        if a["terminal"]:
            if game != dict(game_id=game_id, pair_id=f"{family}-s{seed}", neural_group=seat,
                            base_scenario_id=family, valid=True, status="terminal", winner=winner,
                            turns_played=len(turns) - 1, example_count=2 * len(turns)):
                raise ValueError("training game manifest mismatch")
            return turns


def _build(shards, training_plan, checkpoint, seed_base):
    seeds = (seed_base, seed_base + SEED_STRIDE)
    result = subprocess.run(
        [sys.executable, EXPORT, training_plan, json.dumps(seeds), checkpoint],
        capture_output=True,
    )
    if result.returncode:
        raise ValueError("training plan or checkpoint refused")
    receipt = json.loads(result.stdout)
    files = sorted(Path(shards).glob("*/manifest.json"))
    examples = []
    if not 0 < seed_base <= 2147475728 or len(files) not in (1, 2):
        raise ValueError("invalid smoke shard configuration")
    pairs = []
    indexed = {}
    for path in files:
        manifest = json.loads(path.read_bytes())
        index = manifest["shard_index"]
        if (manifest["manifest_schema_version"] != 1 or manifest["games_unlabeled"] != 0
                or manifest["games_requested"] != 4 // len(files)
                or manifest["shard_count"] != len(files) or index not in range(len(files)) or index in indexed
                or manifest["seed_base"] != seed_base or manifest["preset"] != "smoke"
                or manifest["profile"] != "balanced" or manifest["data_policy"] != POLICY
                or manifest["training_export"] != receipt or manifest["games_failed"] != 0
                or manifest["games_labeled"] != 4 // len(files)):
            raise ValueError("incomplete or incompatible training shard")
        data = (path.parent / "examples.jsonl").read_bytes()
        if hashlib.sha256(data).hexdigest() != manifest["value_sha256"]:
            raise ValueError("training value digest mismatch")
        if len(data.splitlines()) != manifest["example_count"]:
            raise ValueError("training example count mismatch")
        indexed[index] = (data, manifest["games"])

    for index in range(len(files)):
        data, games = indexed[index]
        if len(games) != 4 // len(files):
            raise ValueError("incomplete game manifest")
        games = iter(games)
        batch = [json.loads(line) for line in data.splitlines()]
        rows = iter(batch)
        for seed in seeds[index::len(files)]:
            left, right = (_read_game(rows, receipt, seed, seat, next(games)) for seat in SEATS)
            for key in ("rotation_steps", "variation_seed"):
                if left[0]["terran"]["source"][key] != right[0]["terran"]["source"][key]:
                    raise ValueError("mirrored opening mismatch")
            pair = _pair(left, right)
            if pair:
                pairs.append(pair)
        if list(rows):
            raise ValueError("unexpected training rows")
        examples.extend(batch)
    values, ranking = _jsonl(examples), _jsonl(pairs)
    manifest = dict(training_export=receipt, value_sha256=hashlib.sha256(values).hexdigest(),
                    pair_sha256=hashlib.sha256(ranking).hexdigest())
    return {"examples.jsonl": values, "ranking_pairs.jsonl": ranking, "manifest.json": _jsonl([manifest])}


def merge(output, **inputs):
    files = _build(**inputs)
    output.mkdir()
    for name, data in files.items():
        (output / name).write_bytes(data)


def verified_inputs(args):
    # Reproduce the complete merge, including lineage, from the private exporter
    # outputs. A replacement pair file plus a fresh digest is insufficient.
    expected = _build(args.shards, args.training_plan, args.checkpoint, args.seed_base)
    data = Path(args.data)
    paths = [data, Path(args.ranking_data), data.with_name("manifest.json")]
    for name, path in zip(("examples.jsonl", "ranking_pairs.jsonl", "manifest.json"), paths, strict=True):
        if path.read_bytes() != expected[name]:
            raise ValueError("ranking provenance differs from the verified training export")
    return ([json.loads(line) for line in expected["examples.jsonl"].splitlines()],
            [json.loads(line) for line in expected["ranking_pairs.jsonl"].splitlines()])


def add_inputs(parser):
    parser.add_argument("--training-plan", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--shards", type=Path, required=True)
    parser.add_argument("--seed-base", type=int, required=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_inputs(parser)
    parser.add_argument("--output", type=Path, required=True)
    merge(**vars(parser.parse_args()))
