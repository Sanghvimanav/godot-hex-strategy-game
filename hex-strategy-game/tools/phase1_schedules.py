"""Aggregate verified E04-C observations. No dispatch or checkpoint loading."""
from itertools import product
import math
import random
from statistics import fmean, stdev

from phase1_scaling import summarize

SEEDS = range(225, 230)
TIERS = (178, 1000)
OPTIMIZERS = ("SGD", "AdamW")
STEPS = (200, 500, 1000, 2000, 5000)


def _metrics(point):
    train, held = point["train"], point["held"]
    return dict(train_loss=train["loss"], train_accuracy=train["correct"]/train["actors"],
                held_loss=held["loss"], held_hits=held["correct"])


def _stats(values):
    return dict(mean=fmean(values), sd=stdev(values), values=values)


def analyze(curves):
    """Compare (tier, optimizer, initialization) curves, always in SEEDS order."""
    if (set(curves) != set(product(TIERS, OPTIMIZERS, SEEDS))
            or any(set(c) != set(map(str, STEPS)) for c in curves.values())):
        raise ValueError("incomplete schedule matrix")
    for n, step in product(TIERS, STEPS):
        points = [curves[n, opt, seed][str(step)] for opt, seed in product(OPTIMIZERS, SEEDS)]
        if len({p["batch_sha256"] for p in points}) != 1:
            raise ValueError("mismatched batches")
        for point in points:
            held = point["held"]
            if (held["actors"] != 99 or not 0 <= held["correct"] <= 99
                    or held["accuracy"] != held["correct"]/99
                    or not all(map(math.isfinite, _metrics(point).values()))):
                raise ValueError("invalid scores")
    summaries, contrasts, eligible = [], [], []

    def sample(tier, optimizer, update):
        return [_metrics(curves[tier, optimizer, seed][str(update)]) for seed in SEEDS]

    for n, opt, step in product(TIERS, OPTIMIZERS, STEPS):
        keys = dict(tier=n, optimizer=opt, update=step)
        observed = sample(n, opt, step)
        summaries.append(dict(keys, **{k: _stats([x[k] for x in observed]) for k in observed[0]}))
        controls = {}
        if step != 200:
            controls["updates"] = sample(n, opt, 200)
        if opt != "SGD":
            controls["optimizer"] = sample(n, "SGD", step)
        if n != 178:
            controls["tier"] = sample(178, opt, step)
        for kind, baseline in controls.items():
            row = dict(keys, contrast=kind)
            for metric in observed[0]:
                row[metric] = _stats([x[metric]-y[metric] for x, y in zip(observed, baseline)])
            contrasts.append(row)
            if kind == "updates":
                loss, hits = row["held_loss"], row["held_hits"]
                wins = sum(d <= -.01 and h >= 1 for d, h in zip(loss["values"], hits["values"]))
                row["joint_gains"] = wins
                if wins >= 4 and loss["mean"] <= -.01 and hits["mean"] >= 1:
                    rank = (-wins, loss["mean"], -hits["mean"], step, n, OPTIMIZERS.index(opt))
                    eligible.append((rank, keys))

    fits = [dict(tier=n, optimizer=opt, seed=seed, **summarize(curves[n, opt, seed]))
            for n, opt, seed in product(TIERS, OPTIMIZERS, SEEDS)]
    return dict(seeds=list(SEEDS), summaries=summaries, contrasts=contrasts, fits=fits,
                selected=min(eligible)[1] if eligible else None)


def games(pairs):
    """Verified (Terran, Zerg) results from the longer checkpoint's perspective."""
    scores = dict(win=1, draw=.5, loss=0, cap=.5)
    if len(pairs) > 20 or any(len(pair) != 2 or set(pair)-scores.keys() for pair in pairs):
        raise ValueError("expected up to 20 complete faction swaps")

    def interval(points):
        if not points:
            return dict(mean=None, interval=None)
        rng = random.Random(225)
        means = sorted(fmean(rng.choices(points, k=len(points))) for _ in range(10000))
        return dict(mean=fmean(points), interval=[means[249], means[9749]])

    def counts(results):
        return {key: results.count(key) for key in scores}

    total = counts([r for pair in pairs for r in pair])
    primary = interval([(scores[t]+scores[z])/2 for t, z in pairs])
    scores["cap"] = 0
    sensitivity = interval([(scores[t]+scores[z])/2 for t, z in pairs])
    return dict(overall=total, terran=counts([t for t, _ in pairs]), zerg=counts([z for _, z in pairs]),
                primary=primary, caps_as_losses=sensitivity, pending=20-len(pairs),
                recommend=len(pairs) == 20 and total["cap"] <= 8 and primary["interval"][0] > .5)
