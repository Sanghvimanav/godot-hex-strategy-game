"""Development-only E04-B. Use replay-verified phase1_generation snapshots."""
import re

from full_game_dev import digest
from tactical_audit import decision_id

TIERS = (178, 1000, 5000, 20000)


def source_seed(row):
    """Accept a generated decision or a historical tactical pair, never both."""
    source = row.get("source")
    if isinstance(source, dict):
        if "seed" in source and "game_id" not in source:
            seed = source["seed"]
            if type(seed) is int and seed > 0:
                return seed
        elif "seed" not in source and isinstance(source.get("game_id"), str):
            match = re.fullmatch(r"[a-z_]+-s([1-9][0-9]*)-challenger-(terran|zerg)", source["game_id"])
            if match:
                return int(match[1])
    raise ValueError("invalid opening source")


def freeze(rows, held, training_seeds, *, prefix=()):
    """Keep the frozen ID prefix intact, then order new decisions by hash.

    The caller supplies the approved training allocation and untransformed
    snapshots. Reject unexpected provenance and overlap even if targets differ.
    """
    excluded = set()
    for row in held:
        if source_seed(row) in training_seeds:
            raise ValueError("held-out seed in training allocation")
        excluded.add(digest([row["state"], row["inputs"]]))
    unique = {}
    for row in rows:
        seed = source_seed(row)
        source = row["source"]
        if (set(row) != {"state", "inputs", "turn", "source", "labels", "row_id"}
                or set(source) != {"seed", "turn", "arm", "perspective_group"}
                or seed not in training_seeds or source["arm"] not in ("reference", "explore")
                or digest([row["state"], row["inputs"]]) in excluded):
            raise ValueError("unexpected or held-out source")
        key = decision_id(row)
        if not key or key != row["row_id"] or not row["labels"]["proposal"]["plans"][0]["actions"]:
            raise ValueError("invalid generation example")
        unique.setdefault(key, row)
    prior = set(prefix)
    if len(prior) != len(prefix) or not prior.issubset(unique):
        raise ValueError("missing or repeated frozen decision")
    ordered = [unique[k] for k in prefix]
    ordered.extend(unique[k] for k in sorted(unique.keys() - prior))
    return {n: ordered[:n] for n in TIERS if n <= len(ordered)}


def summarize(curve):
    """Report first observed competence and separate optima, never select weights."""
    steps = sorted(map(int, curve))
    first = None
    for step in steps:
        point = curve[str(step)]
        if point["held"]["loss"] <= 2 and point["held"]["accuracy"] >= .30:
            first = dict(update=step, seconds=point["seconds"])
            break
    return dict(competence=first,
                best_loss_update=min(steps, key=lambda i: curve[str(i)]["held"]["loss"]),
                best_accuracy_update=max(steps, key=lambda i: curve[str(i)]["held"]["accuracy"]))
