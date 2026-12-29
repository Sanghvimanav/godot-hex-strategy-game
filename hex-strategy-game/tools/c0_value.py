"""Frozen C0 occupied-cell embeddings and a supervised seat-score head."""
import re
from statistics import mean
from time import monotonic

import torch
from torch import nn

from economy_transfer import SIDES
from full_game_dev import digest
from phase2_data import verified
from phase2_outcomes import score
from phase2_value import _evaluate, _summary
from proposal_model import distance
import spatial_policy as sp

FORMAT = "c0_position_value_v1"
SOURCE = dict(format=sp.FORMAT, attention=True, seed=225, rows=1000, epoch=1000,
              epoch_unit="optimizer_updates", optimizer="SGD")
RECIPE = dict(seed=225, updates=150, rate=.01, decay=.01)


def valid(model):
    if not isinstance(model, dict) or model.get("format") != FORMAT or model.get("recipe") != RECIPE:
        return False
    for key in ("policy_sha256", "train_sha256"):
        pin = model.get(key)
        if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin):
            return False

    def vector(values, size):
        return (isinstance(values, list) and len(values) == size
                and all(type(v) in (int, float) and abs(v) <= 1000 for v in values))

    for key, prefix, width, size in (("project", "", 28, 12), ("head", "0.", 48, 8), ("head", "2.", 8, 1)):
        layer = model.get(key)
        if not isinstance(layer, dict) or not vector(layer.get(prefix+"bias"), size):
            return False
        matrix = layer.get(prefix+"weight")
        if not isinstance(matrix, list) or len(matrix) != size or not all(vector(row, width) for row in matrix):
            return False
    return set(model["head"]) == {"0.weight", "0.bias", "2.weight", "2.bias"} and set(model["project"]) == {"weight", "bias"}


def _pool(projection, state, inputs, turn):
    board = sp.encode(state, inputs, turn)
    cells = sp._cells(board)
    own = state["observer_group"]
    other, = (side for side in SIDES if side != own)
    features = []
    for channel, target in ((2, other), (3, own)):
        indices = [i for i, row in enumerate(board.channels) if row[channel]]
        x = projection(cells[indices]).relu()
        goal = state["command_hexes"][target]
        proximity = [1 / (1 + distance(board.cells[i], goal)) for i in indices]
        features.extend((x.sum(0), cells.new_tensor(proximity) @ x))
    return torch.cat(features)


def _layers():
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(RECIPE["seed"])
        projection = nn.Linear(28, 12).double().requires_grad_(False)
        head = nn.Sequential(nn.Linear(48, 8), nn.Tanh(), nn.Linear(8, 1)).double()
    return projection, head


@torch.no_grad()
def predict(checkpoint, state, inputs, turn):
    if not valid(checkpoint):
        raise ValueError("invalid C0 value checkpoint")
    projection, head = _layers()
    for layer, key in ((projection, "project"), (head, "head")):
        layer.load_state_dict({k: torch.tensor(v, dtype=sp.DTYPE) for k, v in checkpoint[key].items()})
    return head(_pool(projection, state, inputs, turn)).sigmoid().item()


def _examples(traces, projection):
    rows = []
    for game, trace in enumerate(traces):
        for side in SIDES:
            target = score(trace, side)
            if target is None:
                continue
            for turn, event in enumerate(trace["history"], 1):
                seat = event[side]
                x = _pool(projection, seat["state"], seat["inputs"], turn)
                rows.append((side, x, target, game, turn))
    if not rows:
        raise ValueError("no resolved games")
    return rows


def fit(train, held, reservation, policy, *, evidence=None):
    start = monotonic()
    train, held = verified(train, held, reservation, evidence=evidence)
    if any(policy.get(k) != v for k, v in SOURCE.items()):
        raise ValueError("expected frozen 1,000-update SGD C0")
    projection, head = _layers()
    projection.load_state_dict({k: torch.tensor(policy["weights"]["project."+k], dtype=sp.DTYPE)
                                for k in projection.state_dict()})
    rows = _examples(train, projection)
    x = torch.stack([r[1] for r in rows])
    y = x.new_tensor([r[2] for r in rows])
    center = x.mean(0)
    scale = x.std(0, correction=0).clamp_min(.25)
    normalized = (x-center)/scale
    optimizer = torch.optim.AdamW(head.parameters(), lr=RECIPE["rate"], weight_decay=RECIPE["decay"])
    for _ in range(RECIPE["updates"]):
        optimizer.zero_grad()
        loss = nn.functional.binary_cross_entropy_with_logits(head(normalized).flatten(), y)
        loss.backward()
        optimizer.step()
    # Fold training-set normalization into the first affine layer for live use.
    with torch.no_grad():
        head[0].weight.div_(scale)
        head[0].bias.sub_(head[0].weight @ center)

    def export(layer):
        return {k: v.tolist() for k, v in layer.state_dict().items()}

    model = dict(format=FORMAT, train_sha256=digest(train), policy_sha256=digest(policy),
                 recipe=RECIPE.copy(), project=export(projection), head=export(head))
    if not valid(model):
        raise ValueError("invalid fitted C0 value checkpoint")
    test = _examples(held, projection)
    prior = {side: mean(r[2] for r in rows if r[0] == side) for side in SIDES}
    with torch.no_grad():
        predictions = head(torch.stack([r[1] for r in test])).flatten().sigmoid().tolist()
    scored = [(side, p, y, game, turn) for p, (side, _, y, game, turn) in zip(predictions, test, strict=True)]

    def errors(group):
        examples = [r[:3] for r in group]
        return dict(examples=len(examples),
                    baseline=_evaluate(examples, lambda side, p: prior[side]),
                    value=_evaluate(examples, lambda side, p: p))

    games = [dict(game=i, **errors(r for r in scored if r[3] == i))
             for i in sorted({r[3] for r in scored})]
    stages = {}
    for name, lo, hi in (("1-5", 1, 5), ("6-10", 6, 10), ("11+", 11, 60)):
        stage = [r for r in scored if lo <= r[4] <= hi]
        if stage:
            stages[name] = errors(stage)
    report = dict(checkpoint_sha256=digest(model), train=_summary(train, rows), held=_summary(held, test),
                  train_faction_mean=prior, games=games, stages=stages, **errors(scored))
    report["seconds"] = monotonic()-start
    return model, report
