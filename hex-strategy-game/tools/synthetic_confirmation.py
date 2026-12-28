"""Synthetic fixture adapter for tests only. Cannot run on a real checkout revision."""
from collections import Counter
from copy import deepcopy
import hashlib
import json
import os
import subprocess
import tempfile
import time

from handwritten_arena import PROJECT, ROLES, TARGET_MS

REVISION = "a" * 40
SEEDS = (900000, 900001)
SIDES = ("terran", "zerg")


def _digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _invoke(mode, timeout):
    with tempfile.TemporaryDirectory() as temp:
        command = [os.environ["GODOT"], "--headless", "--log-file", os.path.join(temp, "godot.log"), "--path", str(PROJECT),
               "res://tools/synthetic_confirmation.tscn", "--", str(mode)]
        result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=timeout)
    wire, = [line.removeprefix("PUBLIC_DUELS=") for line in result.stdout.splitlines()
             if line.startswith("PUBLIC_DUELS=")]
    return json.loads(wire)


class PublicDuels:
    def __init__(self, output, digest):
        self.output = output
        self.digest = digest
        self.receipts = []

    def inspect(self):
        return _invoke("identity", 5)

    def play(self, path, folder, godot, revision, remaining_seconds, log):
        deadline = time.monotonic() + remaining_seconds
        seed, = json.loads(path.read_text())["seeds"]
        if revision != REVISION or seed not in SEEDS:
            raise ValueError("public rehearsal only")
        # Bound the entire process (including startup and both seats) more
        # strictly than a single decision. Replay shares the same pair budget.
        def duel():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired("public duel", remaining_seconds)
            return _invoke(seed, min(TARGET_MS / 1000, remaining))

        result = duel()
        replay = duel()
        if any(len(data["games"]) != 2 for data in (result, replay)):
            raise ValueError("missing public pair")
        timings = [game.pop("timings") for game in result["games"]]
        for game in replay["games"]:
            game.pop("timings")
        if _digest(result) != _digest(replay):
            raise ValueError("public replay mismatch")
        manifest, traces = _evidence(result, timings, seed)
        self.receipts.append(_digest([manifest, traces]))
        return manifest, traces

    def audit(self, rows):
        assignments = [(row["seed"], row["repeat"], row["faction"]) for row in rows]
        expected = [(seed, 0, side) for seed in SEEDS for side in SIDES]
        if len(self.receipts) != len(SEEDS) or assignments != expected:
            raise ValueError("missing public pair")
        for index, receipt in enumerate(self.receipts):
            folder = self.output / str(index)
            manifest = json.loads((folder / "manifest.json").read_text())
            traces = [json.loads(line) for line in (folder / "traces.jsonl").read_text().splitlines()]
            if _digest([manifest, traces]) != receipt:
                raise ValueError("archived replay changed")
        # Deliberately withhold promotion safeguards. No screen or league was run.
        return dict(conditions_sha256=self.digest, synthetic_replay_verified=True)


def _evidence(result, timings, seed):
    entries = result.pop("games")
    manifest = dict(result, code_revision=REVISION, rules_version=REVISION, games=[])
    traces = []
    pair = f"public-s{seed}"
    for index, side in enumerate(SIDES):
        turn = entries[index]
        _verify_views(turn, seed)
        state = turn["state_before"]
        winner = turn["outcome"].get("winner", "")
        terminal = bool(turn["outcome"])
        agent = {side: "challenger", SIDES[1-index]: "champion", "": "draw" if terminal else "unresolved"}[winner]
        trace = dict(game_id=f"{pair}-challenger-{side}", pair_id=pair, winner_agent=agent)
        game = dict(trace, valid=True, base_scenario_id="public_duel", scenario_seed=seed,
                    start_sha256=_digest(state), turns_played=1, max_turns=1, winner_group=winner,
                    status="terminal" if terminal else "turn_limit", final_alive_counts=turn["alive_after"],
                    termination_reason=turn["outcome"].get("termination_reason", "turn_limit"))
        for role, faction, profile in zip(ROLES, (SIDES[1-index], side), ("balanced", "fast")):
            settings = turn["settings"][faction]
            if manifest.setdefault(role + "_settings", settings) != settings:
                raise ValueError("inconsistent seat settings")
            manifest[role + "_profile"] = profile
            sims = turn[faction + "_search_simulations"]
            key = role + "_search_simulations"
            manifest[key] = manifest.get(key, 0) + sims
            game[role + "_group"] = faction
            game[role + "_search"] = dict(decisions=1, simulations=sims)
        manifest["games"].append(game)
        traces.append(dict(trace, history=[turn], decision_times_ms=[timings[index]]))
    manifest["counts"] = Counter(g["winner_agent"] for g in manifest["games"])
    manifest["termination_counts"] = Counter(g["termination_reason"] for g in manifest["games"])
    return manifest, traces

def _verify_views(turn, seed):
    # Independent fixture specification. Both units have sight range two.
    groups = []
    close = seed == 900000
    for index, (kind, x, hp, maximum) in enumerate([
            ("marine", 0, 4, 4), ("zergling", -1 if close else -4, 1, 3)]):
        unit = dict(unit_id=index + 1, def_path=f"res://src/unit/definitions/{kind}.tres", cell=[x, 0],
                    health=hp, max_health=maximum, is_active=True, energy=0, max_energy=0, effects=[])
        groups.append(dict(name=SIDES[index], units=[unit], resources=dict(people=index + 1)))
    expected = dict(groups=groups, hex_radius=5, tile_resources={})
    if _digest(turn["state_before"]) != _digest(expected):
        raise ValueError("unexpected opening")
    views = {}
    for index, side in enumerate(SIDES):
        view = deepcopy(expected)
        enemy = view["groups"][1-index]
        enemy["resources"] = {}
        unit, = enemy["units"]
        view.update(observer_group=side, last_seen={})
        if close:
            view["last_seen"][str(unit["unit_id"])] = dict(turn=1, unit=unit)
        else:
            enemy["units"] = []
        views[side] = view
    if _digest(turn["observations"]) != _digest(views):
        raise ValueError("unexpected observation")
