"""Aggregate verified E04-C observations. No dispatch or checkpoint loading."""
from itertools import product
import math
import random
import re
from statistics import fmean, stdev

from full_game_dev import digest
from phase1_scaling import summarize
from tactical_openings import reserve
from tactical_reservations import reserve_openings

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


def games(pairs, *, protocol, allocation, frozen):
    """Score ordered verified receipts against the pre-play E04-C game manifest.

    The operator verifies replays and exports before supplying each attempt
    with its (Terran, Zerg) outcomes from the longer checkpoint's perspective.
    """
    starts = protocol["openings"]
    order = list(SEEDS)*4
    if (len(starts) != 20 or protocol["initializations"] != order or set(frozen) != set(map(str, SEEDS))
            or allocation["pool"] != "development" or digest(allocation) != protocol["allocation_sha256"]):
        raise ValueError("expected frozen E04-C opening and initialization schedule")
    pools, history = allocation["pools"], allocation["history"]
    reservation = reserve_openings(pools, history)
    for case in reserve([], starts):
        reservation.require("development", case["initial"])
    key = digest([pools, history])
    plans = {}
    models = set()
    for index, seed in enumerate(SEEDS):
        plan = frozen[str(seed)]
        if (plan["pool"] != "development" or plan["reservation_sha256"] != key
                or plan["seeds"] != starts[index::5]):
            raise ValueError("comparison differs from reserved schedule")
        for seat in ("control", "checkpoint"):
            model = plan.get(seat, {}).get("sha256", "")
            if not re.fullmatch("[a-f0-9]{64}", model) or model in models:
                raise ValueError("expected five distinct checkpoint and control pairs")
            models.add(model)
        plans[seed] = digest(plan)
    if len(pairs) > len(starts):
        raise ValueError("unexpected extra opening")
    for i, pair in enumerate(pairs):
        receipt = pair["attempt"]
        if (receipt["failure"] is not None or receipt["seed"] != starts[i]
                or receipt["plan_sha256"] != plans[order[i]]):
            raise ValueError("failed or mismatched comparison receipt")
    return _score([pair["outcomes"] for pair in pairs])


def _score(pairs):
    scores = dict(win=1, draw=.5, loss=0, cap=.5)
    if any(len(pair) != 2 or set(pair)-scores.keys() for pair in pairs):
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


def export(fits, target):
    """Regenerate public tables from the verified aggregate in a new directory."""
    import csv

    indexed = {(r["tier"], r["optimizer"], r["seed"]): r for r in fits}
    if len(indexed) != len(fits):
        raise ValueError("duplicate fit")
    result = analyze({key: r["curve"] for key, r in indexed.items()})
    checkpoints, timings, contrasts = [], [], []
    for fit in result["fits"]:
        keys = {k: fit[k] for k in ("tier", "optimizer", "seed")}
        record = indexed[fit["tier"], fit["optimizer"], fit["seed"]]
        first = fit["competence"] or dict(update="miss", seconds=None)
        timings.append(dict(keys, charged_seconds=record["seconds"], first_update=first["update"],
                            first_seconds=first["seconds"], best_loss_update=fit["best_loss_update"],
                            best_hits_update=fit["best_accuracy_update"]))
        for step in STEPS:
            point = record["curve"][str(step)]
            row = dict(keys, update=step, sampled_rows=point["sampled_rows"],
                       draws=point["draws"], elapsed_seconds=point["seconds"])
            for split, factions in (("train", "train_factions"), ("held", "factions")):
                for side in ("all", "terran", "zerg"):
                    metrics = point[split] if side == "all" else point[factions][side]
                    for metric in ("loss", "correct", "actors"):
                        row[f"{split}_{side}_{metric}"] = metrics[metric]
            checkpoints.append(row)
    for contrast in result["contrasts"]:
        row = {k: contrast[k] for k in ("contrast", "tier", "optimizer", "update")}
        row["joint_gains"] = contrast.get("joint_gains")
        for metric in ("train_loss", "train_accuracy", "held_loss", "held_hits"):
            stats = contrast[metric]
            for key in ("mean", "sd"):
                row[f"{metric}_{key}"] = stats[key]
            for seed, value in zip(SEEDS, stats["values"]):
                row[f"{metric}_{seed}"] = value
        contrasts.append(row)
    target.mkdir()
    for name, rows in (("checkpoints", checkpoints), ("fits", timings), ("contrasts", contrasts)):
        with (target / f"{name}.csv").open("x", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=export.__doc__)
    parser.add_argument("aggregate", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    export(json.loads(args.aggregate.read_text())["fits"], args.target)
