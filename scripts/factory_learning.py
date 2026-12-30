"""Two deterministic V2 fixture generations. No dispatch or live research inputs."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))

from experiment_records import check_pools
from research_resources import budget_summary


# Each opening fixes a visible feature index and a signed observation magnitude.
PRACTICE = ({920101: (0, 1)}, {920102: (0, 2), 920103: (1, 2)})
VALIDATION = {920201: (0, 3), 920202: (1, 3)}
CLOCK = datetime(2026, 1, 1, 18, tzinfo=timezone.utc)
# Only these deterministic v1 prefixes may be resumed or reported. A checksum
# supplied by the directory alone cannot establish that its data is synthetic.
PREFIXES = {
    1: "b2f0696c2c4e017fef9bdb157ed5c709c48bc4cb6f976a855a9d339f98cae2a0",
    2: "aa4ac203e5c265a3cf4e1f635b2331cef8f3c132fc9ef68beb1b27ceea708a73",
}


def check_split():
    record = json.loads((ROOT / "docs/ai/research-plan.json").read_text())["record"]
    record["pipeline"]["training_source_ids"] = ["synthetic-practice"]
    record["frozen_conditions"]["fixture_or_seed_source"] = "synthetic-held"
    record["data_sources"] = [
        dict(source_id="synthetic-practice", role="self_play_training"),
        dict(source_id="synthetic-held", role="unfamiliar_evaluation"),
    ]
    seeds = [seed for group in PRACTICE for seed in group]
    registry = dict(datasets=[
        dict(source_id="synthetic-practice", pool="development", training=True, seeds=seeds),
        dict(source_id="synthetic-held", pool="validation", seeds=list(VALIDATION)),
    ])
    check_pools(record, registry, "selection")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def choose(weights, feature, signal):
    return 1 if weights[feature] * signal >= 0 else -1


def paired(openings, weights, opponent=None):
    """Both actors choose blind. Matching the sign earns a point, equal points draw."""
    for seed, (feature, magnitude) in openings.items():
        for faction, sign in (("terran", 1), ("zerg", -1)):
            signal = magnitude * sign
            action = choose(weights, feature, signal)
            reply = choose(weights if opponent is None else opponent, feature, -signal)
            outcome = int(action == sign) - int(reply == -sign)
            game = dict(seed=seed, feature=feature, first_faction=faction)
            yield dict(game, faction=faction, signal=signal, action=action, terminal=outcome)
            if opponent is None:
                other = "zerg" if faction == "terran" else "terran"
                yield dict(game, faction=other, signal=-signal, action=reply, terminal=-outcome)


def generation(number, parent):
    weights = parent["weights"]
    training = list(paired(PRACTICE[number - 1], weights))
    # The signed reward supplies a binary action label. Preserve prior coefficients on draws.
    child = weights.copy()
    for feature in range(len(weights)):
        votes = [r["action"] * r["terminal"] * (1 if r["signal"] > 0 else -1)
                 for r in training if r["feature"] == feature and r["terminal"]]
        if votes:
            child[feature] = sum(votes) / len(votes)
    model = dict(weights=child, parent=digest(parent), generation=number, source=digest(training))
    reference = [0, 0]
    control = list(paired(VALIDATION, weights, reference))
    evaluation = list(paired(VALIDATION, child, reference))

    def score(rows):
        return sum(r["terminal"] + 1 for r in rows) / (2 * len(rows))

    summary = dict(generation=number, parent=model["parent"], checkpoint=digest(model),
                   parent_score=score(control), child_score=score(evaluation),
                   changed_decisions=sum(a["action"] != b["action"] for a, b in zip(control, evaluation)))
    events = []
    for phase, games in [("training", len(training) // 2), ("comparison", len(control) + len(evaluation))]:
        attempt = f"fixture-{number}-{phase}"
        events.append(dict(action="reserve", experiment=attempt, attempt=attempt, seconds=1, games=games,
                           incremental_usd=0, since=CLOCK.isoformat(), day=CLOCK.date().isoformat()))
        events.append(dict(action="finish", attempt=attempt, seconds=1, games=games, failed=False,
                           checkpoint=summary["checkpoint"]))
    return dict(summary=summary, model=model, training=training, control=control, evaluation=evaluation,
                events=events)


def load(root):
    for item in root.iterdir():
        if (item.name not in {"learning.json", ".learning.pending"} or item.is_symlink()
                or not item.is_file() or item.stat().st_nlink != 1):
            raise ValueError("expected an isolated fixture directory")
    path = root / "learning.json"
    if not path.exists():
        return []
    if path.stat().st_size > 65536:
        raise ValueError("oversize fixture")
    state = json.loads(path.read_text())
    steps = state["steps"]
    if (state["schema"] != "offline-learning-v1" or len(steps) not in (1, 2)
            or state["digest"] != digest(steps) or state["digest"] != PREFIXES[len(steps)]):
        raise ValueError("invalid fixture state")
    return steps


def save(root, steps):
    if digest(steps) != PREFIXES[len(steps)]:
        raise ValueError("fixture changed")
    pending = root / ".learning.pending"
    if pending.exists():
        pending.unlink()
    with os.fdopen(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        json.dump(dict(schema="offline-learning-v1", steps=steps, digest=digest(steps)), stream)
        stream.flush()
        os.fsync(stream.fileno())
    pending.replace(root / "learning.json")


def run(root: Path, stop_after: int = 2):
    if type(stop_after) is not int or stop_after not in (1, 2):
        raise ValueError("expected one or two generations")
    check_split()
    root.mkdir(mode=0o700, exist_ok=True)
    directory = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        steps = load(root)
        while len(steps) < stop_after:
            parent = steps[-1]["model"] if steps else dict(weights=[0, 0])
            steps.append(generation(len(steps) + 1, parent))
            save(root, steps)
            os.fsync(directory)
        budget = budget_summary([event for step in steps for event in step["events"]], CLOCK)
        return dict(mode="offline_fixture", status="human_test_hold" if len(steps) == 2 else "stopped",
                    generations=len(steps), champion="handwritten", charged_units=budget["seconds"]["used"],
                    fixture_games=budget["games"]["used"], incremental_usd=budget["incremental_usd"]["used"],
                    lineage=[step["summary"] for step in steps])
    finally:
        os.close(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--stop-after", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.root, args.stop_after)))
    except (OSError, ValueError, KeyError, TypeError, IndexError, RecursionError):
        parser.exit(1, "Offline fixture rejected. Check directory isolation and saved state.\n")
