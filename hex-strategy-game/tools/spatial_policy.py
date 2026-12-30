"""CPU-only CNN imitation policy. Use tactical_corpus.build_corpus before fitting."""
import hashlib
import json
from pathlib import Path
from typing import NamedTuple

import torch
from torch import nn

from full_game_dev import digest
from handwritten_arena import clean_revision
from proposal_model import propose
from proposal_budget import Deadline
from spatial_encoding import encode

FORMAT = "tactical_hex_v1"
DTYPE = torch.float64
WIDTH = 12
MECHANICS = ("min_range", "max_range", "damage", "energy_consumption", "stun_duration",
             "heal_amount", "recharge", "self_damage")


def _ability(action):
    kind = action["type"]
    area = action.get("area_of_effect", {})
    return [int(kind.endswith("move")), int(kind.startswith("fast")), int(kind.startswith("slow")),
            int(action.get("pattern") == "self"), len(area.get("directions", [])), area.get("distance", 0),
            *(action.get(key, 0) for key in MECHANICS)]


def _condition(entity):
    unit = entity.condition
    effects = unit.get("effects", [])
    stats = [unit.get(k, 0) for k in ("health", "max_health", "energy", "max_energy")]
    stats.extend([entity.sight_range, int(unit.get("is_active", True)),
                  sum(e["duration"] for e in effects if e["kind"] == "Stun"),
                  sum(e.get("params", {}).get("heal_per_turn", 0) for e in effects)])
    totals = [0] * 14
    for action in entity.abilities.values():
        totals = [x + y for x, y in zip(totals, _ability(action), strict=True)]
    return stats + totals


def _cells(board):
    # Retain mechanics of observed units even when an ability isn't currently legal.
    cells = [list(flags) + [0] * 22 for flags in board.channels]
    for entity in board.entities:
        # Opposing units can share a cell. Keep both occupancy flags and
        # sum condition and mechanics instead of selecting a last occupant.
        for i, value in enumerate(_condition(entity), start=6):
            cells[entity.cell][i] += value
    return torch.tensor(cells, dtype=DTYPE)


class _Policy(nn.Module):
    def __init__(self, attention):
        super().__init__()
        self.project = nn.Linear(28, WIDTH)
        self.convs = nn.ModuleList(nn.Linear(7 * WIDTH, WIDTH) for _ in range(2))
        # Cache the large action embedding once, before the coordination sweeps.
        self.option = nn.Sequential(nn.Linear(4 * WIDTH + 18, 144), nn.ReLU(),
                                    nn.Linear(144, 104), nn.ReLU(), nn.Linear(104, 16), nn.ReLU())
        self.head = nn.Sequential(nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, 1, bias=False))

        # Initialize after the shared layers so paired seeds have identical starting weights.
        self.qkv = nn.Linear(WIDTH + 28, 3 * WIDTH, bias=False) if attention else None

    def attend(self, board, cells):
        # Ragged by construction. No padding, hidden tracks or stale unit slots.
        def token(index, role, stats):
            flags = [int(i == role) for i in range(4)]
            return torch.cat([cells[index], cells.new_tensor([*board.cells[index], *flags, *stats])])

        tokens = [token(e.cell, 0 if e.own else 1, _condition(e)) for e in board.entities]
        for i, flags in enumerate(board.channels):
            if flags[4]:
                tokens.append(token(i, 2, [0] * 22))
            if flags[5]:
                tokens.append(token(i, 3, [0] * 22))
        query, key, value = self.qkv(torch.stack(tokens)).chunk(3, dim=1)
        return (query @ key.T / WIDTH**0.5).softmax(1) @ value

    def spatial_cells(self, board):
        cells = self.project(_cells(board)).relu()
        gather = torch.tensor([(i, *neighbors) for i, neighbors in enumerate(board.neighbors)])
        for conv in self.convs:
            # -1 always indexes a fresh zero, never a real hex or a projected bias.
            padded = torch.cat([cells, cells.new_zeros((1, WIDTH))])
            cells = conv(padded[gather].flatten(1)).relu()

        return cells

    def embed(self, board):
        cells = self.spatial_cells(board)

        def pool(indices):
            return cells[list(indices)].mean(0) if indices else cells.new_zeros(WIDTH)

        context = self.attend(board, cells) if self.qkv is not None else None
        rows = []
        for action in board.options:
            attrs = [*_ability(action.mechanics), len(action.path), len(action.area),
                     *board.cells[action.target]]
            source = cells[action.source]
            if context is not None:
                source = source + context[action.actor]
            rows.append(torch.cat([source, cells[action.target], pool(action.path),
                                   pool(action.area), cells.new_tensor(attrs)]))
        return self.option(torch.stack(rows))

    def scores(self, embeddings, options, others):
        context = embeddings[others].sum(0)
        features = torch.cat([embeddings[options], context.expand(len(options), -1)], dim=1)
        return features, self.head(features).flatten()


def _model(seed, attention):
    if type(attention) is not bool:
        raise ValueError("invalid attention setting")
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(seed)
        return _Policy(attention).to(dtype=DTYPE)


class ActorTarget(NamedTuple):
    options: list[int]
    others: list[int]
    label: int


def team(row):
    proposal = row["labels"]["proposal"]
    return proposal["plans"][proposal["selected_rank"]]["actions"]


def actor_targets(row):
    selected = team(row)
    legal = row["inputs"]["legal_actions"]
    targets = {a["unit_id"]: legal.index(a) for a in selected}
    if len(targets) != len(selected) or set(targets) != {a["unit_id"] for a in legal}:
        raise ValueError("incomplete or illegal training target")
    tasks = []
    for uid, target in targets.items():
        options = [i for i, a in enumerate(legal) if a["unit_id"] == uid]
        others = [i for actor, i in targets.items() if actor != uid]
        tasks.append(ActorTarget(options, others, options.index(target)))
    return tasks


def _loss(net, row):
    board = encode(row["state"], row["inputs"], row["turn"])
    embeddings = net.embed(board)
    losses = []
    for task in actor_targets(row):
        _, scores = net.scores(embeddings, task.options, task.others)
        losses.append(-scores.log_softmax(0)[task.label])
    return torch.stack(losses).sum()


def _load(descriptor):
    raw = Path(descriptor["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != descriptor["sha256"]:
        raise ValueError("checkpoint digest mismatch")
    model = json.loads(raw)
    for key in ("format", "input_schema", "epoch", "rows", "parent", "corpus_sha256", "train_ids_sha256"):
        if key in descriptor and descriptor[key] != model[key]:
            raise ValueError("checkpoint identity mismatch")
    if model["format"] != FORMAT or model["input_schema"] != "proposal_inputs_v1":
        raise ValueError("unsupported spatial checkpoint")
    net = _model(model["seed"], model["attention"])
    weights = {k: torch.tensor(v, dtype=DTYPE) for k, v in model["weights"].items()}
    if not all((w.abs() <= 1000).all() for w in weights.values()):
        raise ValueError("invalid spatial weights")
    net.load_state_dict(weights)
    return model, net


def fit(corpus, output_dir, *, epochs, seed, limit=None, resume=None, attention=False, remaining_seconds=30):
    """Run through the requested epoch. Each saved epoch is a complete resume point."""
    budget = Deadline(remaining_seconds)
    if type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError("invalid training seed")
    rows = corpus.rows("train", limit=limit)
    if not rows or type(epochs) is not int or epochs < 1:
        raise ValueError("require training decisions and positive epochs")
    budget.remaining()
    # Keep no-order turns in the manifest, but count actor targets just
    # like the linear controls. An empty team contributes no gradient.
    supervised = []
    actors = 0
    for row in rows:
        tasks = actor_targets(row)
        if tasks:
            supervised.append(row)
            actors += len(tasks)
    if not actors:
        raise ValueError("no supervised actor decisions")
    net = _model(seed, attention)
    sources = corpus.manifest["sources"]
    first = sources[0]
    identity = dict(format=FORMAT, input_schema="proposal_inputs_v1", corpus_sha256=corpus.sha256,
                    train_ids_sha256=digest([row["row_id"] for row in rows]), rows=len(rows),
                    seed=seed, optimizer="full_batch_sgd", learning_rate=0.1,
                    parameters=sum(p.numel() for p in net.parameters()), torch_version=str(torch.__version__),
                    plan_sha256=first["plan_sha256"], source_id=first["source_id"],
                    rules_version=first["rules_version"], code_revision=clean_revision(),
                    actor_targets=actors, source_revision=first["code_revision"],
                    datasets={first["source_id"]: dict(sources_sha256=digest(sources))},
                    objective="selected_team_conditional_cross_entropy", dtype="float64",
                    hex_width=WIDTH, hex_layers=len(net.convs), attention=attention,
                    parent=None, ancestry=[])
    start = 0
    if resume is not None:
        saved, net = _load(resume)
        if any(saved[k] != v for k, v in identity.items()):
            raise ValueError("resume configuration or corpus mismatch")
        start = saved["epoch"]
        if type(start) is not int or not 0 < start < epochs:
            raise ValueError("expected a later epoch")
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for epoch in range(start + 1, epochs + 1):
        budget.remaining()
        net.zero_grad()
        loss = 0.
        for row in supervised:
            budget.remaining()
            term = _loss(net, row) / actors
            budget.remaining()
            term.backward()
            loss += term.item()
        budget.remaining()
        with torch.no_grad():
            for p in net.parameters():
                p.add_(p.grad, alpha=-identity["learning_rate"])
        weights = {k: v.tolist() for k, v in net.state_dict().items()}
        model = dict(identity, epoch=epoch, loss_before_step=loss, weights=weights)
        raw = json.dumps(model, sort_keys=True, allow_nan=False).encode()
        path = folder / f"epoch-{epoch}.json"
        budget.remaining()
        with path.open("xb") as stream:
            stream.write(raw)
        descriptor = dict(path=str(path.resolve()), sha256=hashlib.sha256(raw).hexdigest(),
                          format=FORMAT, input_schema=identity["input_schema"])
        _load(descriptor)
        budget.remaining()
    return descriptor


@torch.no_grad()
def reference(descriptor, state, inputs, turn, *, mask=None):
    """Return the decoded team plus both sweeps and final-team scores in parity order."""
    model, net = _load(descriptor)
    return _decode(model, net, state, inputs, encode(state, inputs, turn, mask=mask))


def _decode(model, net, state, inputs, board):
    legal = inputs["legal_actions"]
    embeddings = net.embed(board) if legal else None

    def score(view, inputs, model, order, team):
        others = [legal.index(a) for a in team if a["unit_id"] != order["unit_id"]]
        features, values = net.scores(embeddings, [legal.index(order)], others)
        return features[0].tolist(), values.item()

    trace = []
    return dict(propose(state, inputs, model, scorer=score, trace=trace), trace=trace)


def _native_macs(net, board, scores):
    """Dense and attention multiply-accumulates in one Godot decode."""
    def weights(module):
        return sum(w.numel() for w in module.parameters() if w.ndim == 2)

    work = len(board.cells) * (weights(net.project) + weights(net.convs))
    work += len(board.options) * weights(net.option) + scores * weights(net.head)
    if net.qkv is not None:
        tokens = len(board.entities) + 2
        actors = sum(entity.own for entity in board.entities)
        work += tokens * (weights(net.qkv) + 2 * WIDTH * actors)
    return work


@torch.no_grad()
def compare_attention(corpus, cnn, hybrid):
    """Compare retained proposals on identical internal holdout decisions, without search."""
    report = dict(decisions=0, changed_ids=[])
    models = {}
    for name, descriptor in (("cnn", cnn), ("hybrid", hybrid)):
        model, net = _load(descriptor)
        controls = {k: v for k, v in model.items()
                    if k not in ("weights", "loss_before_step", "attention", "parameters")}
        parameters = sum(p.numel() for p in net.parameters())
        if (model["attention"] != (name == "hybrid") or model["parameters"] != parameters
                or controls != report.setdefault("controls", controls)
                or controls["corpus_sha256"] != corpus.sha256
                or controls["train_ids_sha256"] != digest(corpus.manifest["splits"]["train"][:model["rows"]])):
            raise ValueError("unmatched attention comparison")
        models[name] = model, net
        report[name] = dict(sha256=descriptor["sha256"], parameters=parameters,
                            attention=model["attention"], native_macs=0)

    for row in corpus.rows("holdout"):
        board = encode(row["state"], row["inputs"], row["turn"])
        orders = {}
        for name, (model, net) in models.items():
            result = _decode(model, net, row["state"], row["inputs"], board)
            report[name]["native_macs"] += _native_macs(net, board, len(result["trace"]))
            orders[name] = {a["unit_id"]: a for a in result["actions"]}
        report["decisions"] += 1
        if orders["cnn"] != orders["hybrid"]:
            report["changed_ids"].append(row["row_id"])
    if not report["decisions"]:
        raise ValueError("empty attention holdout")
    return report
