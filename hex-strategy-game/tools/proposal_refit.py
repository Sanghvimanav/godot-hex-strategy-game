"""Independent linear imitation refits on a replay-verified tactical corpus."""
import hashlib
import json
import math
from pathlib import Path
import time

from proposal_budget import Deadline
from full_game_dev import digest
from handwritten_arena import clean_revision
from proposal_model import FORMAT, examples_for, features, fit_epochs

FEATURE_ORDER = (
    "move", "fast", "max_range", "damage", "energy_consumption", "stun_duration",
    "recharge", "move_health_div4", "move_energy_div4", "move_sight_div4",
    "move_goal_progress", "move_home_progress", "at_goal", "at_home",
    "enemy_on_target", "enemy_adjacent_nearest", "same_target", "adjacent_target",
    "movement_overlap",
)


def fit(corpus, output_dir, *, seed, epochs=3, resume=None, limit=None, repeat=False,
        format_id=FORMAT, feature_order=FEATURE_ORDER, encode=features,
        settings=None, remaining_seconds=30):
    """Return retained descriptors. Timings cover this invocation, outside deterministic bytes."""
    started = time.monotonic()

    remaining = Deadline(remaining_seconds).remaining
    if type(seed) is not int or type(epochs) is not int:
        raise ValueError("expected integer seed and epoch count")
    if format_id == FORMAT and (encode is not features or tuple(feature_order) != FEATURE_ORDER or settings):
        raise ValueError("control A requires the original encoding")
    import torch
    rows = corpus.rows("train", limit=limit)
    if repeat:
        counts = corpus.manifest["multiplicities"]
        rows = [row for row in rows for _ in range(counts[row["row_id"]])]
    if not rows:
        raise ValueError("no training decisions")
    source = corpus.manifest["sources"][0]
    source_id = source["source_id"]
    dataset = dict(corpus_sha256=corpus.sha256, split="train",
                   ordered_rows_sha256=digest([r["row_id"] for r in rows]))
    identity = dict(format=format_id, input_schema="proposal_inputs_v1",
                    feature_order=list(feature_order), settings=settings or {},
                    parameter_count=len(feature_order), code_revision=clean_revision(),
                    rules_version=source["rules_version"], plan_sha256=source["plan_sha256"],
                    source_id=source_id, datasets={source_id: dataset}, corpus_sha256=corpus.sha256,
                    parent=None, ancestry=[], rows=len(rows), seed=seed,
                    initialization="zeros", randomness="none", optimizer="full_batch_sgd",
                    learning_rate=.25, updates_per_epoch=1, objective="conditional_cross_entropy",
                    decoder_sweeps=2, dtype="float64", device="cpu", torch_version=torch.__version__)
    start, weights = 0, [0.] * len(feature_order)
    if resume is not None:
        raw = Path(resume["path"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != resume["sha256"]:
            raise ValueError("resume digest mismatch")
        prior = json.loads(raw)
        if any(prior.get(k) != v for k, v in identity.items()):
            raise ValueError("resume conditions changed")
        start, weights = prior["epoch"], prior["weights"]
        if len(weights) != len(feature_order) or not all(math.isfinite(w) and abs(w) <= 1000 for w in weights):
            raise ValueError("invalid resume weights")
    if type(start) is not int or not 0 <= start < epochs:
        raise ValueError("expected a later epoch")
    examples = []
    for row in rows:
        remaining()
        examples.extend(examples_for(row, encode))
    encoded = time.monotonic()
    reports = []
    folder = Path(output_dir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    for epoch, values, loss in fit_epochs(examples, weights, start, epochs, remaining):
        model = dict(identity, epoch=epoch, weights=values, loss=loss)
        raw = json.dumps(model, sort_keys=True, allow_nan=False).encode()
        path = folder / f"refit-{epoch}.json"
        remaining()
        with path.open("xb") as stream:
            stream.write(raw)
        reports.append(dict(path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
                            epoch=epoch, loss=loss, rows=len(rows), updates=epoch-start,
                            elapsed_seconds=time.monotonic()-started, preparation_seconds=encoded-started))
    return reports


def replay(godot, folder, descriptor, *, budget=None):
    from proposal_comparison import rehearse, verify_pair

    budget = budget or Deadline(45)
    plan, attempt = rehearse(folder, godot, descriptor, budget=budget)
    verify_pair(plan, folder, godot, budget.remaining())
    raw = (folder / "rehearse.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != attempt["source_sha256"]:
        raise ValueError("changed rehearsal")
    result = {}
    for game in json.loads(raw)["games"]:
        side = game["challenger_group"]
        turn, = game["history"]
        result[side] = dict(
            inputs_sha256=digest([turn["views"][side], turn["inputs"][side]]),
            score=turn["learned"]["score"], proposal=turn["learned"]["actions"],
            submitted=turn[side + "_actions"],
            candidates=[p["actions"] for p in turn["proposals"][side]["plans"]])
    budget.remaining()
    return result


def compare(godot, folder, control, reference, *, parity=None, rehearsal_seconds=45):
    """Private one-turn diagnostic on the exposed fixture only. Pin both file digests."""
    from proposal_model import _read

    current = _read(control["path"], control["sha256"])
    original = _read(reference["path"], reference["sha256"])
    revision = clean_revision()
    if (original["epoch"] != 3 or current.get("feature_order") != list(FEATURE_ORDER)
            or current.get("code_revision") != revision or current["parent"] is not None):
        raise ValueError("expected independent control A and a pinned Epoch 3 reference")

    def inspect(name, directory, descriptor):
        budget = Deadline(rehearsal_seconds)
        if parity is not None:
            from proposal_parity import check
            parity[name] = check(godot, descriptor, budget=budget)
        return replay(godot, Path(folder) / directory, descriptor, budget=budget)

    left = inspect("A", "control-replay", control)
    right = inspect("stand_in", "reference-replay", reference)
    if clean_revision() != revision:
        raise ValueError("replay code changed")

    seats = differences(left, right)
    return dict(seats=seats, replay_revision=revision, control_sha256=control["sha256"],
                reference_sha256=reference["sha256"], data_effect=None,
                attribution="Same decoder and planner revision. Historical training code and data "
                            "are uncontrolled. Isolate repetition with a matched refit before attribution.")


def differences(left, right):
    def orders(actions):
        return digest(sorted(actions, key=lambda action: action["unit_id"]))

    seats = {}
    for side in ("terran", "zerg"):
        a, b = left[side], right[side]
        if a["inputs_sha256"] != b["inputs_sha256"]:
            raise ValueError("unmatched replay observations or legal orders")
        seats[side] = dict(control=a, reference=b, score_delta=a["score"]-b["score"],
                           proposal_changed=orders(a["proposal"]) != orders(b["proposal"]),
                           orders_changed=orders(a["submitted"]) != orders(b["submitted"]),
                           candidate_changes=set(map(orders, a["candidates"])) != set(map(orders, b["candidates"])))
    return seats
