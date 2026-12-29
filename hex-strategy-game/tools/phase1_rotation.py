"""Read-only E03 checks on the two frozen AdamW checkpoints."""
import argparse
import json
import math
from dataclasses import replace
from pathlib import Path
from statistics import mean

import torch

import phase1_score
from phase1_fit import prepare, team


def verify_frames(rows):
    """Undo each frame in cube coordinates and compare to the original observation."""
    orders = targets = 0
    for row in rows:
        reference, tasks = prepare(row, 0)
        index = {point: i for i, point in enumerate(reference.cells)}
        legal = row["inputs"]["legal_actions"]
        orders += len(legal)
        targets += len(tasks)
        for k in range(6):
            board, labels = prepare(row, k)
            back = []
            for q, r in board.cells:
                # Undo one 60° step by negating and cycling the three axes.
                cube = (q, -q-r, r)
                sign = -1 if k % 2 else 1
                back.append(index[sign * cube[-k % 3], sign * cube[(2-k) % 3]])
            entities = [replace(e, cell=back[e.cell]) for e in board.entities]
            options = [replace(o, source=back[o.source], target=back[o.target],
                               path=tuple(back[i] for i in o.path), area=tuple(back[i] for i in o.area))
                       for o in board.options]
            if (sorted(back) != list(range(len(index))) or
                    board.channels != [reference.channels[i] for i in back] or
                    entities != reference.entities or options != reference.options):
                raise ValueError("Frame changed observation or action geometry")
            if (labels != tasks or [board.order(i) for i in range(len(options))] != legal or
                    [board.order(opts[label]) for opts, _, label in labels] != team(row)):
                raise ValueError("Frame changed legal orders or teacher targets")
    return dict(decisions=len(rows), orders=orders, targets=targets)


def frame_scores(model, rows):
    """Average within each team first, retaining actor-weighted metrics for the archive."""
    if len(set(row["row_id"] for row in rows)) != len(rows):
        raise ValueError("duplicate decisions")
    frames = []
    for k in range(6):
        decisions = [phase1_score.score(model, [row], k)["all"] for row in rows]
        n = sum(d["actors"] for d in decisions)
        hits = sum(d["correct"] for d in decisions)
        actor = dict(actors=n, correct=hits, accuracy=hits/n,
                     loss=sum(d["loss"] * d["actors"] for d in decisions)/n)
        frames.append(dict(decisions=len(rows), actor=actor, loss=mean(d["loss"] for d in decisions),
                           accuracy=mean(d["accuracy"] for d in decisions)))
    return frames


def compare(directory, root):
    result = {}
    for arm in ("e02adam", "e03"):
        phase1_score.report(directory, root, arm)
        train, held = phase1_score.load_split(directory, arm)
        if arm == "e02adam":
            if len({r["row_id"] for r in train + held}) != len(train) + len(held):
                raise ValueError("Duplicate or overlapping decisions")
            reference = train, held
            result["train"] = verify_frames(train)
            result["held"] = verify_frames(held)
        elif (train, held) != reference:
            raise ValueError("Different splits or batch inputs")
        frames = frame_scores(phase1_score.load_model(directory, arm), held)
        archived = json.loads((directory / f"{arm}.json").read_bytes())["200"]["rotations"]
        for actual, expected in zip(frames, archived, strict=True):
            for key, value in actual["actor"].items():
                if not math.isclose(value, expected[key], rel_tol=1e-12):
                    raise ValueError("Archived rotation mismatch")
        result[arm] = frames
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    print(json.dumps(compare(args.directory, args.root), indent=2, allow_nan=False))
