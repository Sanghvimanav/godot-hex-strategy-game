"""CPU conditional order model. Inputs and tie order match proposal_model.gd."""
import hashlib
import json
import math
from pathlib import Path
import time

from tactical_training import verify_pair

FORMAT = "tactical_orders_v1"


def distance(a, b):
    q, r = a[0] - b[0], a[1] - b[1]
    return max(abs(q), abs(r), abs(q+r))


def features(view, inputs, order, team):
    side = view["observer_group"]
    own, enemy = sorted(view["groups"], key=lambda group: group["name"] != side)
    uid = order["unit_id"]
    unit = next(u for u in own["units"] if u["unit_id"] == uid)
    capabilities = inputs["capabilities"][str(uid)]
    action = capabilities["actions"][order["action_key"]]
    target = order["end_point"]
    move = int(bool(order["path"]))
    home = view["command_hexes"][side]
    goal = view["command_hexes"][enemy["name"]]
    others = [a for a in team if a["unit_id"] != uid]
    nearest = min((distance(target, u["cell"]) for u in enemy["units"]), default=12)
    return [
        move, int(action["type"].startswith("fast")), action.get("max_range", 0),
        action.get("damage", 0), action.get("energy_consumption", 0),
        action.get("stun_duration", 0), action.get("recharge", 0),
        move * unit["health"] / 4, move * unit["energy"] / 4,
        move * capabilities["sight_range"] / 4,
        move * (distance(unit["cell"], goal) - distance(target, goal)),
        move * (distance(unit["cell"], home) - distance(target, home)),
        int(target == goal), int(target == home), int(nearest == 0), int(nearest == 1),
        sum(int(a["end_point"] == target) for a in others),
        sum(int(distance(a["end_point"], target) == 1) for a in others),
        sum(int(move and bool(a["path"]) and a["end_point"] == target) for a in others),
    ]


def _choices(inputs):
    choices = {}
    for a in inputs["legal_actions"]:
        choices.setdefault(a["unit_id"], []).append(a)
    return choices


def examples_for(row, encode=features):
    proposal = row["labels"]["proposal"]
    if proposal is None:
        return
    selected = proposal["plans"][proposal["selected_rank"]]["actions"]
    for uid, options in _choices(row["inputs"]).items():
        target = next(a for a in selected if a["unit_id"] == uid)
        yield [encode(row["state"], row["inputs"], a, selected) for a in options], options.index(target)


def _read(path, expected):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("proposal checkpoint digest mismatch")
    model = json.loads(raw)
    if (model["format"] != FORMAT or len(model["weights"]) != 19
            or not all(math.isfinite(w) and abs(w) <= 1000 for w in model["weights"])):
        raise ValueError("incompatible proposal checkpoint")
    return model


def verify_parent(checkpoint, parent, datasets, source_id, ancestry):
    """Bind the declared chain and inherited reservations to the actual parent."""
    prior = _read(checkpoint, parent)
    chain = [dict(sha256=parent, sources=[prior["source_id"]], parent=prior["parent"]), *prior["ancestry"]]
    inherited = {k: v for k, v in datasets.items() if k != source_id}
    if chain != ancestry or inherited != prior["datasets"]:
        raise ValueError("checkpoint ancestry or reserved openings differ")
    return prior


def train(pairs, plan_path, godot, log, output_dir, *, epochs=3, checkpoint=None,
          resume=None, remaining_seconds=30):
    """Train through epoch epochs. Verify every registered pair once per invocation."""
    deadline = time.monotonic() + remaining_seconds

    def remaining():
        seconds = deadline - time.monotonic()
        if not 0 < seconds < math.inf:
            raise TimeoutError("proposal training budget exhausted")
        return seconds

    remaining()
    raw = Path(plan_path).read_bytes()
    plan = json.loads(raw)
    dataset = next(d for d in plan["registry"]["datasets"] if d["source_id"] == plan["source_id"])
    if len(pairs) != len(dataset["seeds"]) or not pairs:
        raise ValueError("require exactly the registered generation")
    identity = dict(format=FORMAT, plan_sha256=hashlib.sha256(raw).hexdigest(),
                    source_id=plan["source_id"], ancestry=plan["ancestry"],
                    rules_version=plan["record"]["frozen_conditions"]["rules_version"])
    sources = {d["source_id"]: d for d in plan["registry"]["datasets"]}
    identity["datasets"] = {key: sources[key] for key in plan["record"]["pipeline"]["training_source_ids"]}
    weights = [0.] * 19
    parent = None
    if checkpoint:
        parent = plan["record"]["frozen_conditions"]["challenger"]["model_or_checkpoint"]
        prior = verify_parent(checkpoint, parent, identity["datasets"], identity["source_id"],
                              identity["ancestry"])
        weights = prior["weights"]
    identity["parent"] = parent
    start = 0
    if resume is not None:
        prior = _read(resume["path"], resume["sha256"])
        if any(prior[key] != value for key, value in identity.items()):
            raise ValueError("incorrect resume generation")
        start, weights = prior["epoch"], prior["weights"]
    if type(epochs) is not int or not 0 <= start < epochs:
        raise ValueError("expected a later epoch")
    examples = []
    rows = 0
    for (bundle, folder), seed in zip(pairs, dataset["seeds"], strict=True):
        verified = verify_pair(bundle, folder, plan_path, godot, log,
                               checkpoint=checkpoint, remaining_seconds=remaining())
        receipt = verified["training_export"]
        if receipt["plan_sha256"] != identity["plan_sha256"] or receipt["seed"] != seed:
            raise ValueError("wrong plan or pair order")
        for row in verified["rows"]:
            remaining()
            if row["labels"]["proposal"] is not None:
                rows += 1
                examples.extend(examples_for(row))
    if not examples:
        raise ValueError("no supervised orders")

    reports = []
    folder = Path(output_dir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    for epoch, values, metric in fit_epochs(examples, weights, start, epochs, remaining):
        model = dict(identity, epoch=epoch, rows=rows, weights=values, loss=metric)
        raw = json.dumps(model, sort_keys=True, allow_nan=False).encode()
        path = folder / f"epoch-{epoch}.json"
        remaining()
        with path.open("xb") as stream:
            stream.write(raw)
        reports.append(dict(epoch=epoch, path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
                            loss=metric, rows=rows, parent=parent))
    return reports


def linear_score(view, inputs, model, order, team):
    values = features(view, inputs, order, team)
    return values, sum(x*w for x, w in zip(values, model["weights"], strict=True))


def propose(view, inputs, model, *, scorer=linear_score, trace=None):
    """Coordinate ascent with one revision sweep and stable first-legal ties."""
    choices = _choices(inputs)
    team = {}

    def score(order):
        values, value = scorer(view, inputs, model, order, team.values())
        if trace is not None:
            trace.append(dict(features=values, score=value))
        return value

    for _ in range(2):
        for uid, options in choices.items():
            team[uid] = max(options, key=score)
    return dict(actions=list(team.values()), legal_count=len(inputs["legal_actions"]),
                score=sum(score(a) for a in team.values()))


def fit_epochs(examples, weights, start, epochs, remaining):
    """Shared deterministic update for original training and independent refits."""
    import torch
    # One deterministic full-batch gradient step per pass. No optimizer buffers.
    x, labels = zip(*examples)
    lengths = torch.tensor([len(options) for options in x])
    matrix = torch.nn.utils.rnn.pad_sequence(
        [torch.tensor(options, dtype=torch.float64) for options in x], batch_first=True)
    padding = torch.arange(matrix.size(1)) >= lengths[:, None]
    y = torch.tensor(labels)
    w = torch.tensor(weights, dtype=torch.float64, requires_grad=True)

    def loss():
        logits = (matrix @ w).masked_fill(padding, -torch.inf)
        return torch.nn.functional.cross_entropy(logits, y)

    for epoch in range(start+1, epochs+1):
        remaining()
        loss().backward()
        with torch.no_grad():
            w -= .25 * w.grad
            w.grad = None
            metric = loss().item()
        yield epoch, w.tolist(), metric
