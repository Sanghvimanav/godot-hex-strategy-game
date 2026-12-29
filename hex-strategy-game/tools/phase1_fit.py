"""Exploratory C0 fits. The supervised controller supplies private data and polling."""
from collections import defaultdict
import hashlib
import random
import time

import torch

import spatial_policy as sp
from phase1_demos import family_index
from spatial_policy import team


def prepare(row, rotation):
    board = sp.encode(row["state"], row["inputs"], row["turn"], rotation=rotation)
    return board, sp.actor_targets(row)


def measure(model, batch):
    losses, hits = [], []
    for board, tasks in batch:
        if not tasks:
            continue
        features = model.embed(board)
        for task in tasks:
            scores = model.scores(features, task.options, task.others)[1]
            losses.append(-scores.log_softmax(0)[task.label])
            hits.append(scores.detach().argmax() == task.label)
    return torch.stack(losses).mean(), int(torch.stack(hits).sum()), len(losses)


def fit(rows, holdout, poll, *, steps, optimizer, rate, rotate=False, demos=(), seed=225,
        scaling=False, sampler_seed=None, checkpoints=None, checkpoint=None):
    """Train continuously, measuring at the update numbers in checkpoints.

    With scaling=True, checkpoint(step, weights) receives an independent
    snapshot at each measurement. seed initializes the model and sampler_seed
    optionally sets a separate seed for drawing minibatches.
    """
    if checkpoint is not None and not scaling:
        raise ValueError("checkpoint callback requires scaling=True")
    started = time.monotonic()
    families = defaultdict(list)
    for row in demos:
        families[row.get("seed")].append(row)
    family_index((seed, row.get("family")) for seed, group in families.items() for row in group)
    sampled = set()
    torch.set_num_threads(1)
    net = sp._model(seed, True)
    opt = {"AdamW": torch.optim.AdamW, "SGD": torch.optim.SGD}[optimizer](net.parameters(), lr=rate)
    rng = random.Random(seed if sampler_seed is None else sampler_seed)
    batches = hashlib.sha256()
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
        if step in (checkpoints if checkpoints is not None else (0, 3, 25, 50, 100, steps)):
            metrics = dict(train=score(rows))
            if holdout:
                metrics["held"] = score(holdout)
            if scaling:
                metrics["factions"] = {
                    side: score([r for r in holdout if r["state"]["observer_group"] == side])
                    for side in ("terran", "zerg")
                }
                if checkpoints is not None:
                    metrics["train_factions"] = {
                        side: score([r for r in rows if r["state"]["observer_group"] == side])
                        for side in ("terran", "zerg")
                    }
                    metrics["draws"] = step * 16
                if checkpoint is not None:
                    checkpoint(step, {k: v.clone() for k, v in net.state_dict().items()})
                metrics["seconds"] = time.monotonic() - started
                metrics["sampled_rows"] = len(sampled)
                metrics["batch_sha256"] = batches.hexdigest()
            elif holdout and step == steps:
                metrics["rotations"] = [score(holdout, k) for k in range(6)]
            curve[str(step)] = metrics
        if step == steps:
            break
        sample = rows
        if holdout:
            indices = rng.sample(range(len(rows)), 16)
            sample = [rows[i] for i in indices]
            if scaling:
                batches.update(bytes(str(indices), "ascii"))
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
