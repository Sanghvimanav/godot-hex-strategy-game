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
FULL = "c0_spatial_value_v1"
MAP = "c0_map_value_v1"
SOURCE = dict(format=sp.FORMAT, attention=True, seed=225, rows=1000, epoch=1000,
              epoch_unit="optimizer_updates", optimizer="SGD")
RECIPE = dict(seed=225, updates=150, rate=.01, decay=.01)


def valid(model):
    if not isinstance(model, dict) or model.get("format") not in (FORMAT, FULL, MAP) or model.get("recipe") != RECIPE:
        return False
    if "_encoder" in model or "_weights" in model:
        return False
    for key in ("policy_sha256", "train_sha256"):
        pin = model.get(key)
        if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin):
            return False

    def vector(values, size):
        return (isinstance(values, list) and len(values) == size
                and all(type(v) in (int, float) and abs(v) <= 1000 for v in values))

    mapped = model["format"] == MAP
    if mapped and not vector(model.get("gate"), 14):
        return False
    if not mapped and "gate" in model:
        return False
    for key, prefix, width, size in (("project", "", 28, 12), ("head", "0.", 60 if mapped else 48, 8), ("head", "2.", 8, 1)):
        layer = model.get(key)
        if not isinstance(layer, dict) or not vector(layer.get(prefix+"bias"), size):
            return False
        matrix = layer.get(prefix+"weight")
        if not isinstance(matrix, list) or len(matrix) != size or not all(vector(row, width) for row in matrix):
            return False
    if model["format"] in (FULL, MAP):
        spatial = model.get("spatial")
        if not isinstance(spatial, dict) or set(spatial) != {
                "convs.0.weight", "convs.0.bias", "convs.1.weight", "convs.1.bias", "qkv.weight"}:
            return False
        for key, matrix in spatial.items():
            if key.endswith(".bias"):
                if not vector(matrix, 12):
                    return False
            else:
                rows, width = (36, 40) if key == "qkv.weight" else (12, 84)
                if not isinstance(matrix, list) or len(matrix) != rows or not all(vector(v, width) for v in matrix):
                    return False
    return set(model["head"]) == {"0.weight", "0.bias", "2.weight", "2.bias"} and set(model["project"]) == {"weight", "bias"}


def _encoder(weights):
    net = sp._model(SOURCE["seed"], True).requires_grad_(False)
    for name, layer in (("project", net.project), ("convs", net.convs), ("qkv", net.qkv)):
        layer.load_state_dict({k: torch.tensor(weights[name+"."+k], dtype=sp.DTYPE) for k in layer.state_dict()})
    return net


def _full_pool(net, board, state, mapped):
    cells = net.spatial_cells(board)
    context = net.attend(board, cells)
    features = []
    for own in (True, False):
        target, = (s for s in SIDES if (s != state["observer_group"]) == own)
        goal = state["command_hexes"][target]
        indices = [i for i, e in enumerate(board.entities) if e.own == own]
        positions = [board.entities[i].cell for i in indices]
        x = cells[positions] + context[indices]
        proximity = [1 / (1 + distance(board.cells[i], goal)) for i in positions]
        features.extend((x.sum(0), cells.new_tensor(proximity) @ x))
    units = torch.cat(features)
    if not mapped:
        return units
    home = state["command_hexes"][state["observer_group"]]
    goal = next(v for k, v in state["command_hexes"].items() if k != state["observer_group"])
    ranges = cells.new_tensor([[distance(p, home), distance(p, goal)] for p in board.cells])
    return units, torch.cat((cells, ranges / (2 * state["hex_radius"])), 1)


def _features(rows, gate):
    if gate is None:
        return torch.stack(rows)
    units, maps = zip(*rows)
    # Mask padding so larger boards in a mixed batch never change another row.
    cells = nn.utils.rnn.pad_sequence(maps, batch_first=True)
    padding = torch.arange(cells.size(1))[None, :] >= torch.tensor(list(map(len, maps)))[:, None]
    logits = (cells @ gate).masked_fill(padding, -torch.inf)
    summary = (logits.softmax(1).unsqueeze(-1) * cells[:, :, :12]).sum(1)
    return torch.cat((torch.stack(units), summary), 1)


def _pool(projection, state, inputs, turn, mapped=False):
    board = sp.encode(state, inputs, turn)
    if not isinstance(projection, nn.Linear):
        return _full_pool(projection, board, state, mapped)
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


def _layers(mapped=False):
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(RECIPE["seed"])
        projection = nn.Linear(28, 12).double().requires_grad_(False)
        head = nn.Sequential(nn.Linear(48, 8), nn.Tanh(), nn.Linear(8, 1)).double()
        if mapped:
            # Start at E's exact initial function, including its unit weights.
            layer = nn.Linear(60, 8).double()
            with torch.no_grad():
                layer.weight.zero_()
                layer.weight[:, :48].copy_(head[0].weight)
                layer.bias.copy_(head[0].bias)
            head[0] = layer
    return projection, head


@torch.no_grad()
def predict(checkpoint, state, inputs, turn):
    if not valid(checkpoint):
        raise ValueError("invalid C0 value checkpoint")
    mapped = checkpoint["format"] == MAP
    projection, head = _layers(mapped)
    for layer, key in ((projection, "project"), (head, "head")):
        layer.load_state_dict({k: torch.tensor(v, dtype=sp.DTYPE) for k, v in checkpoint[key].items()})
    if checkpoint["format"] in (FULL, MAP):
        projection = _encoder({**checkpoint["spatial"], **{"project."+k: v for k, v in checkpoint["project"].items()}})
    gate = torch.tensor(checkpoint["gate"], dtype=sp.DTYPE) if mapped else None
    return head(_features([_pool(projection, state, inputs, turn, mapped)], gate)).sigmoid().item()


def _examples(traces, projection, mapped=False):
    rows = []
    for game, trace in enumerate(traces):
        for side in SIDES:
            target = score(trace, side)
            if target is None:
                continue
            for turn, event in enumerate(trace["history"], 1):
                seat = event[side]
                x = _pool(projection, seat["state"], seat["inputs"], turn, mapped)
                rows.append((side, x, target, game, turn))
    if not rows:
        raise ValueError("no resolved games")
    return rows


def fit(train, held, reservation, policy, *, evidence=None, full=False, mapped=False):
    start = monotonic()
    train, held = verified(train, held, reservation, evidence=evidence)
    if any(policy.get(k) != v for k, v in SOURCE.items()):
        raise ValueError("expected frozen 1,000-update SGD C0")
    if mapped and not full:
        raise ValueError("map pooling requires full C0")
    projection, head = _layers(mapped)
    projection.load_state_dict({k: torch.tensor(policy["weights"]["project."+k], dtype=sp.DTYPE)
                                for k in projection.state_dict()})
    encoder = _encoder(policy["weights"]) if full else projection
    rows = _examples(train, encoder, mapped)
    inputs = [r[1] for r in rows]
    gate = nn.Parameter(torch.zeros(14, dtype=sp.DTYPE)) if mapped else None
    x = _features(inputs, gate).detach()
    y = x.new_tensor([r[2] for r in rows])
    center = x.mean(0)
    scale = x.std(0, correction=0).clamp_min(.25)
    params = list(head.parameters()) + ([gate] if mapped else [])
    optimizer = torch.optim.AdamW(params, lr=RECIPE["rate"], weight_decay=RECIPE["decay"])
    for _ in range(RECIPE["updates"]):
        optimizer.zero_grad()
        normalized = ((_features(inputs, gate) if mapped else x) - center) / scale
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
    if full:
        model.update(format=FULL, spatial={k: v.tolist() for k, v in encoder.state_dict().items()
                                          if k.startswith(("qkv.", "convs."))})
    if mapped:
        model.update(format=MAP, gate=gate.detach().tolist())
    if not valid(model):
        raise ValueError("invalid fitted C0 value checkpoint")
    test = _examples(held, encoder, mapped)
    prior = {side: mean(r[2] for r in rows if r[0] == side) for side in SIDES}
    with torch.no_grad():
        predictions = head(_features([r[1] for r in test], gate)).flatten().sigmoid().tolist()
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
