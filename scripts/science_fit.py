"""One S01 generation inside an active, supervised controller reservation."""
import json
import random

from science_protocol import PARENT, digest, encode, opening
from economy_transfer import SIDES
from phase2_outcomes import score
from proposal_comparison import team_digest
import research_execution as execution
from factory_research import GODOT


def write(path, value):
    with path.open("xb") as stream:
        stream.write(encode(value))


def generate(seed, folder, descriptor, poll, deadline):
    case = opening(seed)
    cells = [unit["cell"] for unit in case["initial"]["groups"][0]["units"]]
    request = dict(seed=seed, checkpoint=descriptor, control=descriptor,
                   map_profile="proposal_comparison_v1",
                   deployment=dict(pool="training", family=case["family"], cells=cells,
                                   geometry_sha256=case["geometry_sha256"]))
    raw = None
    for mode in ("play", "replay"):
        work = folder / f"{seed}-{mode}"
        work.mkdir()
        source, output = work / "request.json", work / "result.json"
        body = encode(dict(request, mode=mode))
        if raw is not None:
            body = body[:-1] + b', "record": ' + raw + b'}'
        source.write_bytes(body)
        poll(2)  # Charge both seats' games conservatively even on interruption.
        execution.run([GODOT, "--headless", "--path", str(folder / "game/hex-strategy-game"),
                       "res://tools/economy_transfer.tscn", "--", str(source), str(output)],
                      work, poll, deadline)
        if mode == "play":
            raw = output.read_bytes()
        elif json.loads(output.read_bytes()) != {"verified": True}:
            raise ValueError("failed reconstruction")
    result = json.loads(raw)
    if (result["initial"] != case["initial"] or result["seed"] != seed
            or len(result["games"]) != 2 or result["pool"] != "training"):
        raise ValueError("unexpected self-play opening")
    return result["games"], digest(raw)


def targets(games):
    from spatial_policy import actor_targets, team
    for game in games:
        winner = game["winner_group"]
        reason = game["termination_reason"]
        if reason == "turn_limit":
            if len(game["history"]) != 60:
                raise ValueError("premature cap")
            continue
        if game["status"] != "terminal":
            raise ValueError("incomplete game")
        for turn in game["history"]:
            for side in SIDES:
                model = turn["models"][side]
                outcome = dict(winner=winner, draw=winner == "", termination_reason=reason)
                result = score(dict(termination=reason, outcome=outcome), side)
                row = dict(state=turn["views"][side], inputs=turn["inputs"][side], turn=turn["turn"])
                key = digest(encode(row))
                row["labels"] = dict(proposal=turn["proposals"][side], score=result)
                chosen = team_digest(team(row))
                if (model["sha256"] != PARENT or row["state"]["observer_group"] != side
                        or chosen != team_digest(turn[side + "_actions"])):
                    raise ValueError("invalid target")
                if actor_targets(row):
                    yield key, row, chosen != team_digest(model["actions"])


def collect(protocol, folder, descriptor, poll, deadline):
    batches, traces, seen = {}, {}, set()
    changed = caps = 0
    for split in ("train", "held"):
        current = set()
        for seed in protocol["pools"][split]:
            games, traces[str(seed)] = generate(seed, folder, descriptor, poll, deadline)
            caps += sum(game["status"] == "turn_limit" for game in games)
            batch = batches[seed] = {}
            for key, row, differs in targets(games):
                if key in seen:
                    raise ValueError("held observation in training")
                if key not in current:
                    batch[key] = row
                    current.add(key)
                    changed += int(differs and split == "train")
            if not batch:
                raise ValueError("no terminal examples for geometry")
        seen.update(current)
    train = {k: v for seed in protocol["pools"]["train"] for k, v in batches[seed].items()}
    if len(train) < protocol["batch"] or not changed:
        raise ValueError("insufficient search signal")
    held = [list(batches[s].values()) for s in protocol["pools"]["held"]]
    return train, held, dict(traces=traces, changed=changed, caps=caps, unique=len(train))


def fit(folder, record, poll, deadline):
    import torch
    import spatial_policy
    from phase1_fit import prepare, measure

    torch.set_num_threads(1)
    descriptor = dict(path=str(folder / "parent.json"), sha256=PARENT,
                      format="tactical_hex_v1", input_schema="proposal_inputs_v1")
    parent, net = spatial_policy._load(descriptor)
    frozen = record["frozen_conditions"]
    protocol = frozen["protocol"]
    train, held, stats = collect(protocol, folder, descriptor, poll, deadline)
    optimizer = torch.optim.SGD(net.parameters(), lr=protocol["rate"])
    rng = random.Random(protocol["sampler_seed"])

    def evaluate():
        losses = []
        with torch.no_grad():
            for group in held:
                total = count = 0
                for row in group:
                    poll()
                    loss, _, actors = measure(net, [prepare(row, 0)])
                    total += float(loss) * actors
                    count += actors
                losses.append(total / count)
        return losses

    stats["parent"] = evaluate()
    rows = list(train.values())
    for _ in range(protocol["updates"]):
        poll()
        optimizer.zero_grad()
        batch = rng.sample(rows, protocol["batch"])
        loss = measure(net, [prepare(row, 0) for row in batch])[0]
        if not torch.isfinite(loss):
            raise ValueError("nonfinite objective")
        loss.backward()
        optimizer.step()
    stats["child"] = evaluate()
    stats["decision"] = ("propose paired evaluation" if all(
        c < p for c, p in zip(stats["child"], stats["parent"], strict=True)) else "stop")
    weights = {k: v.tolist() for k, v in net.state_dict().items()}
    source = record["pipeline"]["training_source_ids"][0]
    child = dict(parent, source_id=source, datasets={**parent["datasets"], source: {str(s): stats["traces"][str(s)] for s in protocol["pools"]["train"]}},
                 ancestry=[PARENT], parent=PARENT, weights=weights, state_dict_sha256=digest(encode(weights)),
                 code_revision=frozen["code_revision"], rules_version=frozen["rules_version"],
                 source_revision=frozen["code_revision"], torch_version=str(torch.__version__),
                 learning_rate=protocol["rate"], epoch=protocol["updates"], rows=len(train),
                 train_ids_sha256=digest(encode(sorted(train))), corpus_sha256=digest(encode(train)),
                 plan_sha256=digest(encode(record)))
    write(folder / "metrics.json", stats)
    poll()
    child["metrics_sha256"] = digest(encode(stats))
    return encode(child)


def verify_evidence(folder, child, record):
    stats = json.loads((folder / "metrics.json").read_bytes())
    if digest(encode(stats)) != json.loads(child)["metrics_sha256"]:
        raise ValueError("changed metrics")
    pools = record["frozen_conditions"]["protocol"]["pools"]
    for seed in pools["train"] + pools["held"]:
        trace = folder / f"{seed}-play/result.json"
        replay = folder / f"{seed}-replay/result.json"
        if (digest(trace.read_bytes()) != stats["traces"][str(seed)]
                or json.loads(replay.read_bytes()) != {"verified": True}):
            raise ValueError("changed replay evidence")
    return stats
