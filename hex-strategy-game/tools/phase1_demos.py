"""Freeze explicitly designated practice traces as a private C0 training snapshot."""
from collections import Counter
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

from economy_transfer import _geometry
from spatial_encoding import encode

TUTORIAL = "arena-playtest-s1701-terran-handwritten-1788887040"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def family(initial):
    # Legacy practice includes asymmetric armies. Use the same symmetry
    # convention as tactical_reservations without its 3v3 catalogue constraint.
    groups = initial["groups"]
    if initial["tile_resources"] or len(groups) != 2 or any(not g["units"] for g in groups):
        raise ValueError("invalid demonstration opening")
    cells, _ = _geometry(initial)
    if any(not float(coord).is_integer() for cell in cells for coord in cell):
        raise ValueError("invalid opening coordinates")
    return digest(([(int(q), int(r)) for q, r in cells], []))


def family_index(pairs):
    """Seed-balanced draws are family-balanced only with a bijection."""
    pairs = set(pairs)
    index = dict(pairs)
    if (len(index) != len(pairs) or len(set(index.values())) != len(pairs)
            or any(type(seed) is not int or not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key)
                   for seed, key in pairs)):
        raise ValueError("invalid practice seed to family mapping")
    return index


def check_independent(snapshot, openings):
    if (not isinstance(snapshot, dict) or not isinstance(snapshot.get("sources"), dict)
            or not isinstance(snapshot.get("families"), list)
            or any(type(seed) is not int for seed in snapshot["sources"].values())
            or any(not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key)
                   for key in snapshot["families"])):
        raise ValueError("invalid practice reservation")
    retired = set(snapshot["families"])
    seeds = set(snapshot["sources"].values())
    if not seeds or len(retired) != len(seeds):
        raise ValueError("incomplete practice reservation")
    for initial in openings:
        seed = initial.get("arena_metadata", {}).get("scenario_seed")
        if seed in seeds or family(initial) in retired:
            raise ValueError("independent opening overlap with practice")


def prepare(paths, manifest):
    practice = manifest["practice"]
    missing = set(practice)
    labels, games, sources = {}, [], {}
    for path in paths:
        raw = path.read_bytes()
        key = hashlib.sha256(raw).hexdigest()
        if key not in missing:
            continue
        missing.remove(key)
        game = json.loads(raw, parse_float=number)
        if game["game_id"] == TUTORIAL:
            continue
        turns = game["turns"]
        seed = turns[0]["state_before"]["arena_metadata"]["scenario_seed"]
        if type(seed) is not int or seed != practice[key]:
            raise ValueError("Register the new training family before import")
        stocks = [g["resources"] for g in turns[0]["state_before"]["groups"]]
        frames = []
        for turn_id, turn in enumerate(turns, 1):
            world = turn["state_before"]
            if (turn["turn"] != turn_id or world["tile_resources"]
                    or world["arena_metadata"]["scenario_seed"] != seed
                    or any([g["resources"] for g in state["groups"]] != stocks
                           for state in (world, turn["state_after"]))):
                raise ValueError("Expected consecutive tactical turns with inert stores")
            frames.append(dict(world=world, number=turn_id))
            labels[key, turn_id] = turn["human_actions"]
        sources[key] = seed
        games.append(dict(id=key, side=game["human_group"], turns=frames))
    if missing:
        raise ValueError("missing designated practice traces")
    games.sort(key=lambda game: game["id"])
    index = family_index((sources[g["id"]], family(g["turns"][0]["world"])) for g in games)
    families = sorted(index.values())
    check_independent(dict(sources=sources, families=families), manifest["independent"])
    return games, sources, labels, index


def canonical(action, legal):
    # PureStateLegalActions only builds paths for moves. Preserve exact move paths.
    if action["action_key"] in {"attack_ray", "attack_hydralisk"} and action not in legal:
        current = dict(action, path=[])
        if legal.count(current) == 1:
            return current
    return action


def collect(views, labels, sources):
    rows, rejected = {}, Counter()
    for row in views:
        key = row.pop("id")
        team = labels.pop((key, row["turn"]))
        legal = row["inputs"]["legal_actions"]
        actors = {a["unit_id"] for a in legal}
        if not team or len(team) != len(actors) or {a["unit_id"] for a in team} != actors:
            rejected["incomplete_or_empty"] += 1
            continue
        team = [canonical(a, legal) for a in team]
        if any(a not in legal for a in team):
            rejected["illegal"] += 1
            continue
        encode(row["state"], row["inputs"], row["turn"])
        row["labels"] = {"proposal": {"plans": [{"actions": sorted(team, key=lambda a: a["unit_id"])}],
                                     "selected_rank": 0}}
        rid = digest(row)
        if rid in rows:
            rejected["duplicate"] += 1
            continue
        rows[rid] = dict(row, trace=key, seed=sources[key])
    if labels or not rows:
        raise ValueError("Missing projections or no legal demonstrations")
    return dict(sources=sources, rows=rows, rejected=dict(rejected))


def number(value):
    # Godot JSON parsing round-trips integral coordinates as floats.
    n = float(value)
    return int(n) if n.is_integer() else n


def main(dest, manifest, paths):
    if dest.exists():
        raise FileExistsError("snapshot already frozen")
    games, sources, labels, index = prepare(paths, manifest)
    with tempfile.TemporaryDirectory() as temp:
        src, out = Path(temp)/"frames.json", Path(temp)/"views.jsonl"
        src.write_text(json.dumps(games))
        subprocess.run([os.environ["GODOT"], "--headless", "--log-file", str(Path(temp)/"projection.log"),
                        "--path", str(Path(__file__).resolve().parents[1]),
                        "res://tools/phase1_views.tscn", "--", str(src), str(out)], check=True, timeout=60)
        data = collect((json.loads(line, parse_float=number) for line in out.read_text().splitlines()), labels, sources)
    data["families"] = sorted(index.values())
    for row in data["rows"].values():
        row["family"] = index[row["seed"]]
    with open(dest, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        json.dump(data, f, sort_keys=True)
    print(len(sources), len(data["rows"]), data["rejected"], len(index))


if __name__ == "__main__":
    os.umask(0o077)
    main(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), list(map(Path, sys.argv[3:])))
