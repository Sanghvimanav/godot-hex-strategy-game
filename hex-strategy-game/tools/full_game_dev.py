"""Run or recheck one local development pair. No evaluation pools or gate inputs."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from handwritten_arena import PROJECT, ROLES, clean_revision


IDENTITY = dict(benchmark="development_full_game", arena_suite_version="dev-v1",
                map_profile="economy_elimination_v1")
FACTIONS = ("terran", "zerg")
CHALLENGERS = ("balanced", "selective", "retain", "vanguard_sentinel")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def plan(seed, max_turns, challenger):
    if (type(seed) is not int or not 1 <= seed <= 64
            or type(max_turns) is not int or not 1 <= max_turns <= 100
            or challenger not in CHALLENGERS):
        raise ValueError("unsupported development configuration")
    return dict(seed=seed, max_turns=max_turns, champion="balanced", challenger=challenger)


def summarize(config, opening, pair):
    """Verify the observed pair before asking Godot to replay its orders."""
    seed = config["seed"]
    family = "extraction" if seed % 2 else "production"
    initial = opening["initial_state"]
    if not isinstance(initial, dict) or not initial:
        raise ValueError("missing initial state")
    expected = dict(seed=seed, family=family, initial_state=initial)
    games = pair["games"]
    if (digest(opening) != digest(expected)
            or digest(pair) != digest(dict(expected, **config, games=games))
            or not isinstance(games, list) or len(games) != 2):
        raise ValueError("opening, profile, cap or pair mismatch")
    start = digest(initial)
    rows = []
    times = {role: [] for role in ROLES}
    for side, other, game in zip(FACTIONS, reversed(FACTIONS), games):
        history = game["history"]
        if ((game["challenger_group"], game["champion_group"]) != (side, other)
                or not isinstance(history, list) or not 1 <= len(history) <= config["max_turns"]
                or type(game["turns_played"]) is not int or game["turns_played"] != len(history)):
            raise ValueError("invalid mirrored seats or turn count")
        before = start
        for index, turn in enumerate(history, 1):
            after = turn["state_after"]
            if (type(turn["turn"]) is not int or turn["turn"] != index
                    or digest(turn["state_before"]) != before or not isinstance(after, dict) or not after
                    or any(not isinstance(turn.get(f + "_actions"), list) for f in FACTIONS)):
                raise ValueError("invalid turn, orders or state chain")
            before = digest(after)
            views = turn.get("observation_sha256", {})
            if set(views) != set(FACTIONS) or any(
                    not isinstance(v, str) or not re.fullmatch("[a-f0-9]{64}", v) for v in views.values()):
                raise ValueError("missing seat observations")
            samples = turn.get("decision_times_ms", {})
            if set(samples) != set(FACTIONS) or any(
                    type(ms) not in (int, float) or not math.isfinite(ms) or ms <= 0 for ms in samples.values()):
                raise ValueError("invalid decision timing")
            for role in ROLES:
                times[role].append(samples[game[role + "_group"]])
            counts = turn["alive_after"]
            flags = turn["command_hex_capture_completed"]
            if (set(flags) != set(FACTIONS) or any(value is not False for value in flags.values())
                    or set(counts) != set(FACTIONS)
                    or any(type(n) is not int or n < 0 for n in counts.values())):
                raise ValueError("invalid elimination evidence")
            survivors = [f for f in FACTIONS if counts[f]]
            if len(survivors) < 2 and index != len(history):
                raise ValueError("continued after elimination")
        if len(survivors) < 2:
            winner = survivors[0] if survivors else ""
            result = ("terminal", "elimination", winner)
            outcome = {side: "win", other: "loss", "": "draw"}[winner]
        elif len(history) == config["max_turns"]:
            result = ("turn_limit", "turn_limit", "")
            outcome = "unresolved"
        else:
            raise ValueError("premature termination")
        if (game["status"], game["termination_reason"], game["winner"]) != result:
            raise ValueError("inconsistent outcome")
        rows.append(dict(challenger_group=side, outcome=outcome, turns=len(history),
                         termination_reason=result[1], start_sha256=start, final_sha256=before))
    timing = {}
    for role, samples in times.items():
        samples.sort()
        n = len(samples)
        timing[role] = dict(decisions=n, p50_ms=samples[(n-1)//2], p95_ms=samples[(95*n-1)//100],
                            max_ms=samples[-1])
    return dict(family=family, games=rows, timing=timing, pair_sha256=digest(pair))


def execute(work, godot, seconds, archive=None, config=None):
    """Use one shared wall-clock allowance, including initialization and replay."""
    if not 0 < seconds <= 3600:
        raise ValueError("seconds must be positive and at most 3600")
    deadline = time.monotonic() + seconds

    def remaining():
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired(godot, seconds)
        return left

    def invoke(mode, **fields):
        request = work / f"{mode}-request.json"
        output = work / f"{mode}.json"
        request.write_text(json.dumps(dict(mode=mode, **fields), allow_nan=False))
        command = [godot, "--headless", "--path", str(PROJECT), "res://tools/full_game_dev.tscn",
                   "--", f"--request={request}", f"--output={output}"]
        log = work / f"{mode}.log"
        with log.open("w") as stream:
            subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, check=True, timeout=remaining())
        if "ERROR:" in log.read_text():
            raise ValueError(f"Godot errors during {mode}")
        return json.loads(output.read_bytes())

    revision = clean_revision()
    identity = invoke("identity")
    if identity != IDENTITY:
        raise ValueError("unsupported development suite")
    if archive is not None:
        saved = json.loads((archive / "report.json").read_bytes())
        config = saved["config"]
    if config != plan(config["seed"], config["max_turns"], config["challenger"]):
        raise ValueError("unexpected configuration")
    opening = invoke("inspect", seed=config["seed"])
    if archive is None:
        pair = invoke("pair", **config)
    else:
        for name, observed in (("identity", identity), ("inspect", opening), ("pair-request", dict(mode="pair", **config))):
            if digest(json.loads((archive / f"{name}.json").read_bytes())) != digest(observed):
                raise ValueError("archive inputs disagree with installed suite or report")
        pair = json.loads((archive / "pair.json").read_bytes())
    report = dict(identity=identity, revision=revision, config=config, **summarize(config, opening, pair))
    if archive is not None and digest(saved) != digest(report):
        raise ValueError("archive or revision mismatch")
    if digest(invoke("audit", **config, record=pair)) != digest({"verified": True}) or clean_revision() != revision:
        raise ValueError("replay failed or revision changed")
    remaining()
    return report


def run(folder, godot, seconds, config):
    folder = folder.resolve()
    if PROJECT.parent in folder.parents:
        raise ValueError("keep development evidence outside the checkout")
    folder.mkdir(mode=0o700)
    try:
        report = execute(folder, godot, seconds, config=config)
        (folder / "report.json").write_text(json.dumps(report, allow_nan=False))
        return report
    except Exception as error:
        reason = "seconds_cap" if isinstance(error, subprocess.TimeoutExpired) else type(error).__name__
        (folder / "stop.json").write_text(json.dumps(dict(reason=reason, seconds_cap=seconds, config=config)))
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="new private directory outside checkout")
    action.add_argument("--audit", type=Path, help="replay an existing pair without planning")
    parser.add_argument("--seed", type=int, help="development fixture number 1..64")
    parser.add_argument("--max-turns", type=int, help="default 60")
    parser.add_argument("--challenger", choices=CHALLENGERS, help="default selective")
    parser.add_argument("--seconds", type=int, default=300)
    parser.add_argument("--godot", default=os.getenv("GODOT", "godot"))
    args = parser.parse_args()
    if args.audit:
        if any(v is not None for v in (args.seed, args.challenger, args.max_turns)):
            parser.error("audit uses the archived configuration")
        with tempfile.TemporaryDirectory() as work:
            report = execute(Path(work), args.godot, args.seconds, archive=args.audit)
    else:
        if args.seed is None:
            parser.error("--out requires --seed")
        config = plan(args.seed, args.max_turns if args.max_turns is not None else 60,
                      args.challenger or "selective")
        report = run(args.out, args.godot, args.seconds, config)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
