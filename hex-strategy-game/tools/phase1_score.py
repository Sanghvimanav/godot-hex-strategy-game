"""Read-only scoring of the frozen Phase 1 C0 development checkpoints."""
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path

import torch

from phase1_fit import measure, prepare, team


@torch.no_grad()
def score(model, rows, rotation=0):
    """Report actor-weighted conditional metrics by observer and overall."""
    groups = defaultdict(list)
    for row in rows:
        if team(row):
            groups[row["state"]["observer_group"]].append(prepare(row, rotation))
    result = {}
    total, hits, actors = 0., 0, 0
    for side, batch in groups.items():
        loss, correct, n = measure(model, batch)
        result[side] = dict(loss=float(loss), correct=correct, actors=n, accuracy=correct/n)
        total += float(loss) * n
        hits += correct
        actors += n
    if not actors:
        raise ValueError("No actor targets")
    result["all"] = dict(loss=total/actors, correct=hits, actors=actors, accuracy=hits/actors)
    return result


def load_model(directory, arm):
    import spatial_policy as sp

    receipt = json.loads((directory / f"exp-phase1-{arm}-84feb55-receipt.json").read_bytes())
    raw = (directory / f"{arm}.pt").read_bytes()
    if receipt["failed"] or hashlib.sha256(raw).hexdigest() != receipt["checkpoint"]:
        raise ValueError("Unverified checkpoint")
    net = sp._model(225, True)
    net.load_state_dict(torch.load(io.BytesIO(raw), weights_only=True, map_location="cpu"))
    return net.eval()


def load_split(directory, arm="e02adam"):
    from full_game_dev import digest
    from tactical_corpus import _Corpus
    from phase1_scaling import source_seed

    frozen = json.loads((directory / f"{arm}-predeclared.json").read_bytes())["frozen_conditions"]
    data = json.loads((directory / "corpus.json").read_bytes())
    corpus = _Corpus(data["manifest"], data["examples"])
    if corpus.sha256 != frozen["corpus_sha256"]:
        raise ValueError("Unexpected corpus manifest")
    train, held = [], []
    for row in corpus.rows():
        if source_seed(row) in frozen["holdout"]:
            held.append(row)
        elif team(row):
            train.append(row)
    if len(held) != 44 or digest([r["row_id"] for r in train]) != frozen["training_rows"]:
        raise ValueError("Unexpected opening split")
    return train, held


def report(directory, root, arm):
    """Authenticate final scores against the private completed record."""
    import math

    ident = f"exp-phase1-{arm}-84feb55"
    record = json.loads((root / "records" / f"{ident}.json").read_bytes())
    if record["status"] != "completed":
        raise ValueError("Experiment incomplete")

    def checked(path, expected):
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Evidence digest mismatch")
        return raw

    evidence = checked(root / "evidence" / f"{ident}.json", record["raw_evidence"][0]["sha256"])
    manifest = json.loads(evidence)
    checked(directory / f"{arm}-predeclared.json", manifest["planned_record_sha256"])
    for name in ("run.py", "corpus.json", f"{arm}.json", f"{arm}.pt", f"{ident}-receipt.json"):
        checked(directory / name, manifest["sha256"][name])

    model = load_model(directory, arm)
    curve = json.loads((directory / f"{arm}.json").read_bytes())
    result = {}
    for split, rows in zip(("train", "held"), load_split(directory, arm)):
        result[split] = score(model, rows)
        for key, value in result[split]["all"].items():
            if not math.isclose(value, curve["200"][split][key], rel_tol=1e-12):
                raise ValueError("Final score mismatch")
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("arms", nargs="+", choices=("e02sgd", "e02adam", "e03", "human"))
    args = parser.parse_args()
    torch.set_num_threads(1)
    print(json.dumps({arm: report(args.directory, args.root, arm) for arm in args.arms},
                     indent=2, allow_nan=False))
