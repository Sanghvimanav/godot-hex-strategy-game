"""Replay the frozen 84feb55 sampling schedule and score saved C0 weights only."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random

import torch

from phase1_fit import prepare, team


def exposure(teachers, demos, steps=200):
    """Reconstruct row draws in original file order, counting repeated actors."""
    families = defaultdict(list)
    for i, row in enumerate(demos):
        families[row["seed"]].append(i)
    rng, human = random.Random(225), random.Random(225)
    control, teacher, practice = Counter(), Counter(), Counter()
    for _ in range(steps):
        batch = rng.sample(range(len(teachers)), 16)
        control.update(batch)
        teacher.update(batch[:12])
        for key in human.choices(sorted(families), k=4):
            practice[human.choice(families[key])] += 1

    def counts(rows, draws):
        actors = sum(count * len(team(rows[i])) for i, count in draws.items())
        return dict(draws=draws.total(), unique=len(draws), actors=actors)

    groups = []
    for indices in sorted(families.values(), key=len):
        subset = Counter({i: practice[i] for i in indices if practice[i]})
        groups.append(dict(rows=len(indices), **counts(demos, subset)))
    return dict(control=counts(teachers, control), teacher=counts(teachers, teacher),
                human=counts(demos, practice), families=groups)


@torch.no_grad()
def tactics(net, rows):
    """Count exact actor hits by teacher ability and tally model preferences."""
    result = defaultdict(lambda: dict(targets=0, correct=0, predicted=0))
    for row in rows:
        if not team(row):
            continue
        board, tasks = prepare(row, 0)
        features = net.embed(board)
        actions = row["inputs"]["legal_actions"]
        for options, others, label in tasks:
            choice = int(net.scores(features, options, others)[1].argmax())
            target = result[actions[options[label]]["action_key"]]
            target["targets"] += 1
            target["correct"] += int(choice == label)
            result[actions[options[choice]]["action_key"]]["predicted"] += 1
    return dict(result)


def practice_rows(snapshot, frozen, traces):
    """Rebuild the original reservations in memory from designated recordings."""
    import phase1_demos as demos
    from tactical_openings import opening

    raw = snapshot.read_bytes()
    if hashlib.sha256(raw).hexdigest() != frozen["human_sha256"]:
        raise ValueError("Unexpected practice snapshot")
    data = json.loads(raw)
    held = [dict(opening(seed)["initial"], arena_metadata=dict(scenario_seed=seed))
            for seed in frozen["holdout"]]
    games, sources, _, families = demos.prepare(traces, dict(practice=data["sources"], independent=held))
    pairs = {(sources[g["id"]], demos.family(g["turns"][0]["world"])) for g in games}
    rows = list(data["rows"].values())
    if (sources != frozen["human_sources"] or len(pairs) != len(families)
            or len(pairs) != len(set(sources.values()))
            or {r["seed"] for r in rows} != set(sources.values())
            or any(sources[r["trace"]] != r["seed"] for r in rows)):
        raise ValueError("Sampling seeds do not match practice families")
    return rows


def compare(directory, root, traces):
    from phase1_score import load_model, load_split, report

    result = {}
    plans = []
    for arm in ("e03", "human"):
        held_scores = report(directory, root, arm)["held"]
        plan = json.loads((directory / f"{arm}-predeclared.json").read_bytes())["frozen_conditions"]
        plans.append(plan)
        train, held = load_split(directory, arm)
        net = load_model(directory, arm)
        result[arm] = dict(held=held_scores, tactics=tactics(net, held))
    if any(plans[0][key] != plans[1][key] for key in
           ("training_rows", "holdout", "corpus_sha256", "protocol_sha256", "settings", "budget")):
        raise ValueError("Unmatched conditions")
    practice = practice_rows(directory / "snapshot.json", plans[1], traces)
    result["exposure"] = exposure(train, practice, plans[1]["settings"]["steps"])
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("practice_directory", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    print(json.dumps(compare(args.directory, args.root, args.practice_directory.glob("*/trace.json")),
                     indent=2, allow_nan=False))
