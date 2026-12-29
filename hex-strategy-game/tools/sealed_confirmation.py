"""Evaluator-only, one-use Sentinel full-game confirmation. Never changes a default."""
import argparse
from collections import Counter
from contextlib import closing, contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import signal
import sqlite3
import subprocess
import time

import confirmation
import experiment_records as records
import full_game_gate as gate
import handwritten_arena as arena
from research_resources import Request


def summary(games, planned):
    """Report verified rows even when independent findings are unavailable."""
    counts = Counter(game["outcome"] for game in games)
    verified = len(games)
    resolved = counts["win"] + counts["loss"] + counts["draw"]
    points = counts["win"] + 0.5 * counts["draw"]
    return dict(planned=planned, verified=verified, complete=verified == planned,
                interval_95=gate.descriptive_interval(games),
                outcomes=counts, resolution=resolved / verified if verified else None,
                score=points / resolved if resolved else None,
                score_unresolved_as_losses=points / verified if verified else None,
                max_decision_ms=max((game["max_decision_ms"] for game in games), default=None),
                termination_by_faction={
                    side: Counter(game["termination_reason"] for game in games
                                  if game["faction"] == side and "termination_reason" in game)
                    for side in gate.FACTIONS},
                by_faction={side: Counter(game["outcome"] for game in games if game["faction"] == side)
                            for side in gate.FACTIONS})


def _save(path, data):
    with path.open("x") as handle:
        json.dump(data, handle, sort_keys=True, allow_nan=False, indent=2)
        handle.write("\n")


def _external(root):
    if root.resolve().is_relative_to(arena.PROJECT.parent) or root.is_symlink():
        raise ValueError("require evaluator custody outside checkout")


def initialize(root, first_use):
    _external(root)
    if first_use is not True:
        raise ValueError("require confirmed first pool and no other private exclusions")
    root.mkdir(mode=0o700)
    with closing(sqlite3.connect(root / "consumed.sqlite")) as db:
        db.execute("CREATE TABLE claims (key TEXT PRIMARY KEY)")
    _save(root / "registry.json", dict(datasets=[], retired=[]))
    _save(root / "custody.json", dict(first_pool=True, no_other_private_exclusions=True))


def inventory(root):
    _external(root)
    if root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise ValueError("expected private evaluator directory")
    for name in ("registry.json", "custody.json", "consumed.sqlite"):
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing permanent custody file")
    if json.loads((root / "custody.json").read_text()) != dict(first_pool=True, no_other_private_exclusions=True):
        raise ValueError("missing clearance")
    registry = json.loads((root / "registry.json").read_text())
    if set(registry) != {"datasets", "retired"}:
        raise ValueError("require registry including retirements")
    return registry


def draw(registry, openings, next_seed, *, command=False):
    if not 6 <= openings <= 5000 or openings % 6:
        raise ValueError("expected balanced sample in multiples of six")
    known = json.loads(Path(__file__).with_name("known_datasets.json").read_text())
    excluded = {seed for dataset in known["datasets"] + registry["datasets"] for seed in dataset["seeds"]}
    # Historical validation, Track A, training, and unused #158 inspection starts.
    excluded.update(range(1, 65), range(101, 107), range(640000, 640016), range(650000, 650032), range(710000, 710192),
                    range(873000, 873016), (800000, 807919))
    if command:
        from economy_transfer import geometry
        seen = {geometry(seed) for seed in excluded}
    seeds = []
    counts = Counter()
    while len(seeds) < openings:
        seed = next_seed()
        if seed not in excluded and counts[seed % 6] < openings // 6:
            if command:
                key = geometry(seed)
                if key in seen:
                    continue
                seen.add(key)
            seeds.append(seed)
            excluded.add(seed)
            counts[seed % 6] += 1
    return seeds


EXPERIMENT = "exp-sentinel-confirmation-127"
COMMAND_EXPERIMENT = "exp-sentinel-command-127"
COMMAND_SOURCE = "economy-command-127"
COMMAND_FOLDER = "economy_command_v1"


def _prior_inventory(root):
    registry = inventory(root)
    if not (root / "freeze-started").is_file():
        raise ValueError("need prior settled confirmation")
    out, prior = _archive(root)
    owner = prior["owner"]
    source = "economy-transfer-127"
    conditions = prior["record"]["frozen_conditions"]
    seeds = conditions["plan"]["seeds"]
    settlement = json.loads((out / "settlement.json").read_text())
    if (owner["version"] != gate.SENTINEL_VERSION or owner["conditions_sha256"] != out.name
            or prior["record"]["experiment_id"] != EXPERIMENT or conditions["fixture_or_seed_source"] != source
            or len(seeds) != 6 or registry != prior["registry"]
            or not any(d["source_id"] == source and d["seeds"] == seeds for d in registry["datasets"])
            or settlement["games"] != 12
            or settlement["report_sha256"] != hashlib.sha256((out / "report.json").read_bytes()).hexdigest()):
        raise ValueError("prior archive or exclusions changed")
    required = {"claim:" + owner["claim_id"], "pool:" + source, *(f"seed:{seed}" for seed in seeds)}
    path = root.resolve() / "consumed.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not required.issubset(key for key, in db.execute("SELECT key FROM claims")):
            raise ValueError("missing prior claims")
    return registry


def freeze(root, openings, seconds, next_seed, *, command=False):
    registry = _prior_inventory(root) if command else inventory(root)
    experiment = COMMAND_EXPERIMENT if command else EXPERIMENT
    source = COMMAND_SOURCE if command else "economy-transfer-127"
    version = gate.COMMAND_VERSION if command else gate.SENTINEL_VERSION
    hypothesis = "Sentinel improves on Balanced on unfamiliar economy maps."
    if command:
        if (openings, seconds) != (6, 3600):
            raise ValueError("expected six Command openings and 3600 seconds")
        hypothesis = "Sentinel improves on Balanced on unfamiliar economy maps with Command objectives."
        root = root / COMMAND_FOLDER
    if not 5 <= seconds <= 3600:
        raise ValueError("invalid time budget")
    revision = arena.clean_revision()
    if command:
        root.mkdir(mode=0o700)
    # Retain even an interrupted draw. No redraw or replacement.
    (root / "freeze-started").touch(exist_ok=False)
    seeds = draw(registry, openings, next_seed, command=command)
    plan = dict(experiment_id=experiment, hypothesis=hypothesis,
                champion=dict(name="balanced", own=4, replies=4), challenger=dict(name="vanguard_sentinel", own=4, replies=4),
                benchmark="decisive_full_game", comparison="search", repeats=1, seeds=seeds,
                game_cap=2 * openings, seconds_cap=seconds, incremental_usd=0)
    record = arena.freeze(plan, revision)
    record.update(frozen_conditions=confirmation.local_conditions(plan, revision, source, command=command),
                  data_sources=[dict(source_id=source, role="unfamiliar_evaluation")],
                  next_decision="Await independent review. Keep Balanced.",
                  promotion_gate=dict(gate_version=version, snapshot=dict(gate.SNAPSHOT),
                                      state="not_assessed"))
    registry["datasets"].append(dict(source_id=source, pool="sealed", seeds=seeds))
    records.check_pools(record, registry, "confirmation")
    _save(root / "planned.json", record)
    _save(root / "registry.new", registry)
    (root / "registry.new").replace(root / "registry.json")
    return dict(conditions_sha256=gate.conditions_digest(record), version=version,
                revision=revision, openings=openings, games=2 * openings, seconds=seconds, incremental_usd=0)


class MonitoredSuite:
    def __init__(self, adapter, admission, request, start):
        self.adapter = adapter
        self.admission = admission
        self.request = request
        # Reserve two seconds for evidence and two for ledger settlement.
        self.deadline = start + request.seconds - 4
        self.reserved = False
        self.games = 0

    def inspect(self):
        return self.adapter.inspect()

    @contextmanager
    def supervise(self):
        previous = signal.signal(signal.SIGALRM, self.poll)
        try:
            self.poll()
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)

    def hard_stop(self, *_):
        raise TimeoutError("confirmation settlement reserve reached")

    def reserve_settlement(self):
        signal.signal(signal.SIGALRM, self.hard_stop)
        left = self.deadline + 2 - time.monotonic()
        if left <= 0:
            self.hard_stop()
        signal.setitimer(signal.ITIMER_REAL, left)

    def poll(self, *_):
        # Bound the probe itself, without re-entering an admission lock.
        self.reserve_settlement()
        reason = self.admission.poll(self.request.attempt, games=self.games) if self.reserved else None
        left = self.deadline - time.monotonic()
        if reason == "attempt_seconds" or left <= 0:
            raise subprocess.TimeoutExpired("confirmation", self.request.seconds)
        if reason and reason != "attempt_games":
            raise ValueError(reason)
        signal.signal(signal.SIGALRM, self.poll)
        signal.setitimer(signal.ITIMER_REAL, min(3, left))
        return left

    def play(self, path, folder, godot, revision, remaining, log):
        left = min(remaining, self.poll())
        if self.games + 2 > self.request.games:
            raise ValueError("excess pair")
        # Charge an interrupted pair in full, including if only one seat launched.
        self.games += 2
        result = self.adapter.play(path, folder, godot, revision, left, log)
        self.poll()
        return result


def dispatch(root, admission, suite, *, run, command=False):
    start = time.monotonic()
    registry = _prior_inventory(root) if command else inventory(root)
    folder = root / COMMAND_FOLDER if command else root
    if folder.is_symlink():
        raise ValueError("expected private evaluator directory")
    record = json.loads((folder / "planned.json").read_text())
    frozen = record["frozen_conditions"]
    plan = frozen["plan"]
    owner = json.loads((folder / "owner.json").read_text())
    screen = json.loads((folder / "screen.json").read_text())
    experiment = COMMAND_EXPERIMENT if command else EXPERIMENT
    version = gate.COMMAND_VERSION if command else gate.SENTINEL_VERSION
    if record["experiment_id"] != experiment or owner["version"] != version:
        raise ValueError("wrong confirmation")
    if command:
        seeds = plan["seeds"]
        if (frozen["fixture_or_seed_source"] != COMMAND_SOURCE or len(seeds) != 6
                or (plan["seconds_cap"], plan["game_cap"], plan["repeats"]) != (3600, 12, 1)):
            raise ValueError("wrong Command sample or budget")
        # Reapply the same exclusions to the frozen sequence without drawing replacements.
        try:
            draw(registry, 6, iter(seeds).__next__, command=True)
        except StopIteration as exc:
            raise ValueError("exposed or unbalanced Command openings") from exc
        registry["datasets"].append(dict(source_id=COMMAND_SOURCE, pool="sealed", seeds=seeds))
        if registry != json.loads((folder / "registry.json").read_text()):
            raise ValueError("Command registry changed")
    # Withhold all findings until an independent post-run assessment.
    inputs = dict(owner=owner, screen=screen, audit=lambda rows: {})
    request = Request(experiment, experiment + ":1", plan["seconds_cap"], plan["game_cap"], 0)
    monitor = MonitoredSuite(suite, admission, request, start)
    failed = True
    try:
        with monitor.supervise():
            confirmation.preflight(record, registry, suite=monitor, **inputs)
            confirmation.check_claim(root, registry, frozen, owner["claim_id"])
            state = admission.controller.status()
            if state.get("simulation") or state.get("schedule"):
                raise ValueError("expected supervised local ledger")
            if reason := admission.check(request):
                raise ValueError(reason)
            if not run:
                return dict(preflight="ready", claimed=False)
            admission.reserve(request)
            monitor.reserved = True
            measurement = confirmation.run(record, registry, root, suite=monitor, **inputs)
            monitor.reserve_settlement()
            result = report(root, command=command)
            failed = len(measurement["games"]) != request.games
    finally:
        if monitor.reserved:
            seconds = max(1, math.ceil(time.monotonic() - start))
            admission.finish(request.attempt, seconds=seconds, games=monitor.games,
                             failed=failed or seconds > request.seconds, settle_overrun=True)
            if time.monotonic() - start > request.seconds:
                raise TimeoutError("confirmation exceeded time budget")
    out = root / owner["conditions_sha256"]
    _save(out / "settlement.json", dict(seconds=seconds, games=monitor.games,
                                        report_sha256=result["report_sha256"]))
    return result


def _archive(root, command=False):
    inventory(root)
    folder = root / COMMAND_FOLDER if command else root
    record = json.loads((folder / "planned.json").read_text())
    out = root / gate.conditions_digest(record)
    frozen = json.loads((out / "freeze.json").read_text())
    if frozen["record"] != record or frozen["owner"] != json.loads((folder / "owner.json").read_text()):
        raise ValueError("archive mismatch")
    return out, frozen


def report(root, *, command=False):
    out, frozen = _archive(root, command)
    planned = frozen["record"]["frozen_conditions"]["plan"]["game_cap"]
    path = out / "report.json"
    if not path.exists():
        path = out / "partial.json"
    raw = path.read_bytes()
    data = json.loads(raw)
    return dict(summary(data["games"], planned), verdict="blocked", stop=data["stop"],
                timing=data.get("timing"), elapsed_seconds=data["elapsed_seconds"], incremental_usd=0,
                report_sha256=hashlib.sha256(raw).hexdigest())


def assess(root, *, command=False):
    out, frozen = _archive(root, command)
    audit = json.loads((out / "audit.json").read_text())
    settlement = json.loads((out / "settlement.json").read_text())
    raw = (out / "report.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != audit["report_sha256"] or digest != settlement["report_sha256"]:
        raise ValueError("assessment requires matching report")
    owner = frozen["owner"]
    assessment = gate.review(frozen["record"], frozen["registry"], json.loads(raw)["games"], audit["safeguards"],
                             approved_version=owner["version"], approved_conditions_sha256=owner["conditions_sha256"])
    _save(out / "assessment.json", dict(assessment, report_sha256=digest))
    return assessment


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "freeze", "preflight", "run", "report", "assess"):
        command = commands.add_parser(action)
        command.add_argument("root", type=Path)
        if action == "init":
            command.add_argument("--first-pool-no-private-exclusions", action="store_true")
        else:
            command.add_argument("--command", action="store_true", help="separate economy_command_v1 follow-up")
        if action == "freeze":
            command.add_argument("--openings", required=True, type=int)
            command.add_argument("--seconds", required=True, type=int)
    args = parser.parse_args(argv)
    if args.action == "init":
        return initialize(args.root, args.first_pool_no_private_exclusions)
    if args.action == "report":
        return report(args.root, command=args.command)
    if args.action == "assess":
        return assess(args.root, command=args.command)
    if args.action == "freeze":
        return freeze(args.root, args.openings, args.seconds, lambda: secrets.randbelow(2**31 - 1) + 1, command=args.command)
    import economy_transfer
    from sentinel_screen import shared_admission

    return dispatch(args.root, shared_admission(args.root), economy_transfer.TransferSuite(command=args.command),
                    run=args.action == "run", command=args.command)


if __name__ == "__main__":
    os.umask(0o077)
    result = main()
    if result is not None:
        print(json.dumps(result, allow_nan=False, sort_keys=True))
