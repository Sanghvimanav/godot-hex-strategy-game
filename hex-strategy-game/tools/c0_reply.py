"""C0 D. Predict an opposing action and signed progress from the observer's view."""
import hashlib
import json
import math
from pathlib import Path
from statistics import mean
from time import monotonic

from economy_transfer import SIDES
from full_game_dev import digest
from phase2_data import verified
from proposal_model import distance

KEYS = ("rest", "move_short", "attack_short", "rest_no_energy", "attack_ray",
        "recruit_people", "mine_crystal", "resupply_adjacent", "fast_move", "reload",
        "attack_hydralisk", "evolve_baneling", "evolve_hydralisk", "other")
RECIPE = dict(updates=200, rate=.01, seed=288, weighting="equal_visible_game")


def _actors(view):
    side = view["observer_group"]
    own, enemy = sorted(view["groups"], key=lambda g: g["name"] != side)
    home, goal = (view["command_hexes"][team["name"]] for team in (own, enemy))
    actors = {}
    for u in enemy["units"]:
        cell = u["cell"]
        nearest = min((distance(cell, v["cell"]) for v in own["units"]), default=12)
        actors[u["unit_id"]] = [
            1., float(side == "zerg"), u["health"]/4, u["max_health"]/4,
            u["energy"]/4, u["max_energy"]/4, distance(cell, home)/12,
            distance(cell, goal)/12, nearest/12, len(own["units"])/5, len(enemy["units"])/5,
        ]
    return actors


def _rows(games):
    hidden = 0
    rows = []
    for i, trace in enumerate(games):
        for event in trace["history"]:
            for side, other in (SIDES, SIDES[::-1]):
                view = event[side]["state"]
                home = view["command_hexes"][side]
                actors = _actors(view)
                for order in event[other]["played"]:
                    x = actors.get(order["unit_id"])
                    if x is None:
                        hidden += 1
                        continue
                    key = order["action_key"]
                    progress = round(12*x[6]) - distance(order["end_point"], home)
                    label = 5*KEYS.index(key if key in KEYS else "other") + min(4, max(0, progress+2))
                    rows.append((i, x, int(label)))
    return rows, hidden


def _summarize(loss, correct, game, count, hidden):
    per_game = []
    for i in range(count):
        mask = game == i
        if mask.any():
            per_game.append(dict(visible=int(mask.sum()), nll=loss[mask].mean().item(),
                                 accuracy=correct[mask].double().mean().item()))
        else:
            per_game.append(dict(visible=0, nll=None, accuracy=None))
    result = dict(visible=len(game), hidden=hidden, per_game=per_game)
    for metric in ("nll", "accuracy"):
        values = [g[metric] for g in per_game if g["visible"]]
        result[metric] = mean(values) if values else None
        if len(values) > 1:
            loo = [(sum(values)-v)/(len(values)-1) for v in values]
            result[metric+"_leave_one_out"] = [min(loo), max(loo)]
    return result


def fit(train, held, reservation, *, evidence):
    """Use verified reference games including caps. No targets from unseen actors."""
    start = monotonic()
    import torch
    from torch import nn
    training, holdout = verified(train, held, reservation, evidence=evidence)
    rows, hidden = _rows(training)
    if not rows:
        raise ValueError("no visible orders in training")
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(RECIPE["seed"])
        net = nn.Sequential(nn.Linear(10, 16), nn.Tanh(), nn.Linear(16, 70)).double()
    optimizer = torch.optim.Adam(net.parameters(), lr=RECIPE["rate"])

    def tensors(samples):
        return (torch.tensor([i for i, _, _ in samples], dtype=torch.long),
                torch.tensor([x[1:] for _, x, _ in samples], dtype=torch.double).reshape(-1, 10),
                torch.tensor([y for _, _, y in samples], dtype=torch.long))

    game, features, targets = tensors(rows)
    weights = 1 / game.bincount()[game].double()
    # A constant predictor fitted on exactly the same game weights. Give
    # unseen classes a total of at most one game of prior mass.
    prior = targets.bincount(weights=weights, minlength=70) + 1/70
    criterion = nn.CrossEntropyLoss(reduction="none")
    for _ in range(RECIPE["updates"]):
        optimizer.zero_grad()
        losses = criterion(net(features), targets)
        ((losses * weights).sum()/weights.sum()).backward()
        optimizer.step()

    def matrix(layer):
        return torch.cat([layer.bias[:, None], layer.weight], dim=1).tolist()

    with torch.no_grad():
        model = dict(format="c0_reply_v1", train_sha256=digest(training), recipe=RECIPE.copy(),
                     hidden=matrix(net[0]), output=matrix(net[2]))
        report = dict(recipe=RECIPE.copy(), checkpoint_sha256=digest(model),
                      train=dict(visible=len(rows), hidden=hidden, games=len(training),
                                 visible_games=len(game.unique())))
        held_rows, held_hidden = _rows(holdout)
        game, features, targets = tensors(held_rows)
        logits = net(features)
        report["held"] = _summarize(criterion(logits, targets), logits.argmax(1) == targets,
                                     game, len(holdout), held_hidden)
        baseline = prior.log().expand_as(logits)
        report["baseline"] = _summarize(criterion(baseline, targets), baseline.argmax(1) == targets,
                                         game, len(holdout), held_hidden)
    report["seconds"] = monotonic()-start
    return model, report


def _empty_reply(view, trace):
    enemy = next(g for g in view["groups"] if g["name"] != view["observer_group"])
    selection = (trace.get("width"), trace.get("pool_size"), trace.get("selected"))
    if not enemy["units"]:
        return selection == (0, 0, [])
    # PureStateLegalActions suppresses orders only after a stun's pending tick.
    # The planner still emits one empty joint plan, so rank() samples no actor.
    return selection == (1, 1, [0]) and all(
        any(effect.get("kind") == "Stun" and effect.get("duration", 0) > 0
            and not effect.get("pending_first_tick", False) for effect in unit.get("effects", []))
        for unit in enemy["units"]
    )


def verify_samples(descriptor, games):
    """Independently replay the first visible actor's logits on each D decision."""
    raw = Path(descriptor["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != descriptor["sha256"]:
        raise ValueError("reply checkpoint digest mismatch")
    model = json.loads(raw)
    if model.get("format") != "c0_reply_v1":
        raise ValueError("wrong reply format")

    def dot(row, x):
        return sum(a*b for a, b in zip(row, x, strict=True))

    for game in games:
        for turn in game["history"]:
            trace = turn["reply"]
            if trace["sha256"] != descriptor["sha256"]:
                raise ValueError("wrong reply checkpoint")
            view = turn["views"][game["challenger_group"]]
            actors = _actors(view)
            count = trace["evaluations"]
            sample = trace["sample"]
            if count == 0 and sample == {} and _empty_reply(view, trace):
                continue
            x = actors.get(sample.get("unit_id"))
            if x is None or not 0 < count <= len(actors):
                raise ValueError("missing or unobserved reply sample")
            hidden = [1., *(math.tanh(dot(row, x)) for row in model["hidden"])]
            logits = [dot(row, hidden) for row in model["output"]]
            if not all(math.isclose(p, q, abs_tol=1e-6)
                       for p, q in zip(logits, sample["logits"], strict=True)):
                raise ValueError("engine reply prediction mismatch")
