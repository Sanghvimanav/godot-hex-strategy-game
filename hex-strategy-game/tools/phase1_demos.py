"""Freeze explicitly designated practice traces as a private C0 training snapshot."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from spatial_encoding import encode

TUTORIAL = "arena-playtest-s1701-terran-handwritten-1788887040"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def prepare(paths):
    labels, games, sources = {}, [], {}
    for path in paths:
        raw = path.read_bytes()
        game = json.loads(raw)
        if game["game_id"] == TUTORIAL:
            continue
        key = hashlib.sha256(raw).hexdigest()
        if key in sources:
            continue
        turns = game["turns"]
        seed = turns[0]["state_before"]["arena_metadata"]["scenario_seed"]
        if seed not in (1701, 17539, 9620, 33377):
            raise ValueError("Register the new training family before import")
        stocks = [g["resources"] for g in turns[0]["state_before"]["groups"]]
        frames = []
        for number, turn in enumerate(turns, 1):
            world = turn["state_before"]
            if (turn["turn"] != number or world["tile_resources"]
                    or world["arena_metadata"]["scenario_seed"] != seed
                    or any([g["resources"] for g in state["groups"]] != stocks
                           for state in (world, turn["state_after"]))):
                raise ValueError("Expected consecutive tactical turns with inert stores")
            frames.append(dict(world=world, number=number))
            labels[key, number] = turn["human_actions"]
        sources[key] = seed
        games.append(dict(id=key, side=game["human_group"], turns=frames))
    return games, sources, labels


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


def main(dest, paths):
    games, sources, labels = prepare(paths)
    with tempfile.TemporaryDirectory() as temp:
        src, out = Path(temp)/"frames.json", Path(temp)/"views.jsonl"
        src.write_text(json.dumps(games))
        subprocess.run([os.environ["GODOT"], "--headless", "--path", str(Path(__file__).resolve().parents[1]),
                        "res://tools/phase1_views.tscn", "--", str(src), str(out)], check=True, timeout=60)
        data = collect((json.loads(line, parse_float=number) for line in out.read_text().splitlines()), labels, sources)
    with dest.open("x") as f:
        json.dump(data, f, sort_keys=True)
    print(len(sources), len(data["rows"]), data["rejected"], Counter(r["seed"] for r in data["rows"].values()))


if __name__ == "__main__":
    os.umask(0o077)
    main(Path(sys.argv[1]), list(map(Path, sys.argv[2:])))
