"""Exploratory C0 fits. The supervised controller supplies private data and polling."""
from collections import defaultdict
import random
import time

import torch

import spatial_policy as sp
from phase1_demos import family_index


def team(row):
    proposal = row["labels"]["proposal"]
    return proposal["plans"][proposal["selected_rank"]]["actions"]


def prepare(row, rotation):
    board = sp.encode(row["state"], row["inputs"], row["turn"], rotation=rotation)
    legal = row["inputs"]["legal_actions"]
    targets = {a["unit_id"]: legal.index(a) for a in team(row)}
    if len(targets) != len(team(row)) or set(targets) != {a["unit_id"] for a in legal}:
        raise ValueError("Incomplete actor targets")
    tasks = []
    for uid, index in targets.items():
        options = [i for i, a in enumerate(legal) if a["unit_id"] == uid]
        others = [i for u, i in targets.items() if uid != u]
        tasks.append((options, others, options.index(index)))
    return board, tasks


def measure(model, batch):
    losses, hits = [], []
    for board, tasks in batch:
        if not tasks:
            continue
        features = model.embed(board)
        for options, others, label in tasks:
            scores = model.scores(features, options, others)[1]
            losses.append(-scores.log_softmax(0)[label])
            hits.append(scores.detach().argmax() == label)
    return torch.stack(losses).mean(), int(torch.stack(hits).sum()), len(losses)


def fit(rows, holdout, poll, *, steps, optimizer, rate, rotate=False, demos=(), seed=225, scaling=False):
    started = time.monotonic()
    families = defaultdict(list)
    for row in demos:
        families[row.get("seed")].append(row)
    family_index((seed, row.get("family")) for seed, group in families.items() for row in group)
    sampled = set()
    torch.set_num_threads(1)
    net = sp._model(seed, True)
    opt = {"AdamW": torch.optim.AdamW, "SGD": torch.optim.SGD}[optimizer](net.parameters(), lr=rate)
    rng = random.Random(seed)
    human_rng = random.Random(seed)
    cache = {}

    def batch(group, angle=0):
        for row in group:
            key = id(row), angle
            if key not in cache:
                cache[key] = prepare(row, angle)
            yield cache[key]

    @torch.no_grad()
    def score(group, angle=0):
        loss, hits, n = measure(net, batch(group, angle))
        return dict(loss=float(loss), correct=hits, actors=n, accuracy=hits/n)

    curve = {}
    for step in range(steps + 1):
        if step % 5 == 0:
            poll()
        if step in (0, 3, 25, 50, 100, steps):
            metrics = dict(train=score(rows))
            if holdout:
                metrics["held"] = score(holdout)
            if scaling:
                metrics["factions"] = {
                    side: score([r for r in holdout if r["state"]["observer_group"] == side])
                    for side in ("terran", "zerg")
                }
                metrics["seconds"] = time.monotonic() - started
                metrics["sampled_rows"] = len(sampled)
            elif holdout and step == steps:
                metrics["rotations"] = [score(holdout, k) for k in range(6)]
            curve[str(step)] = metrics
        if step == steps:
            break
        sample = rows if not holdout else rng.sample(rows, 16)
        if families:
            sample = sample[:-4] + [human_rng.choice(families[k]) for k in
                                   human_rng.choices(sorted(families), k=4)]
        if scaling:
            sampled.update(map(id, sample))
        opt.zero_grad()
        loss = measure(net, batch(sample, step % 6 if rotate else 0))[0]
        if not torch.isfinite(loss):
            raise ValueError("Nonfinite loss")
        loss.backward()
        opt.step()
    return curve, net.state_dict()
