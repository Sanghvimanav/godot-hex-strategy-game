"""Local economy adapter. Trusted custody, approval and one-use claims belong to confirmation."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

import ai_cli
from full_game_dev import digest
from handwritten_arena import PROJECT, ROLES, clean_revision
from sentinel_screen import ARMS, roster

IDENTITY = dict(benchmark="decisive_full_game", arena_suite_version=1, map_profile="economy_transfer_v1")
COMMAND_IDENTITY = dict(benchmark="decisive_full_game", arena_suite_version=2, map_profile="economy_command_v1")
FAMILIES = ("central", "flanks", "expansion")
SIDES = ("terran", "zerg")
CAP = 60


def _invoke(folder, godot, deadline, log, mode, *, raw_output=False, record_json=None, **fields):
    request = folder / (mode + "-request.json")
    output = folder / (mode + ".json")
    with request.open("x") as stream:
        header = json.dumps(dict(mode=mode, **fields), allow_nan=False)
        if record_json is None:
            stream.write(header)
        else:
            # Godot 4.6 parses small decimals differently in exponent notation.
            # Embed the validated worker JSON without a Python float round trip.
            stream.write(header[:-1] + ', "record": ' + record_json + '}')
    command = [godot, "--headless", "--log-file", str(folder / (mode + ".log")),
               "--path", str(PROJECT), "res://tools/economy_transfer.tscn", "--", str(request), str(output)]
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("worker budget exhausted")
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=remaining)
    log.write(result.stdout)
    if result.returncode or "SCRIPT ERROR:" in result.stdout or not output.is_file():
        raise ValueError(f"invalid economy transfer {mode}")
    return output.read_text(encoding="utf-8") if raw_output else json.loads(output.read_bytes())


def _initial(seed, *, command=False):
    """Separate reconstruction from the approved unit and map specifications."""
    b = hashlib.sha256(str(seed).encode()).digest()
    cells = [(4, -(b[0] % 3)), (1+b[1]%2, -(b[2]%3)), (3, 1+b[3]%2),
             (3, -(b[4]%3)), (-1-b[5]%2, b[6]%3), (-3, b[7]%3)]
    deposits = [[(0, 0), (0, 1), (0, -1), (1, 1)],
                [(0, 4), (1, -4), (-1, 4), (0, -4)],
                [(4, -5), (5, -4), (-2, 5), (-1, 5)]][seed % 3]
    tiles = {}
    for i, (x, y) in enumerate([cells[2], cells[3], cells[5], *deposits]):
        amount = 20 if i % 2 else 10
        tiles[f"{x},{y}"] = dict(resource_type="crystal" if i % 2 else "people",
                                 amount=amount, max_amount=amount)
    units = []
    for i, (name, health, energy, maximum) in enumerate([
            ("terran_base", 6, 0, 5), ("marine", 4, 0, 0), ("scout", 2, 0, 0),
            ("excavator", 2, 3, 3), ("zergling", 3, 0, 0), ("fester", 6, 0, 0)]):
        units.append(dict(unit_id=i+1, def_path=f"res://src/unit/definitions/{name}.tres", cell=list(cells[i]),
                          health=health, max_health=health, energy=energy, max_energy=maximum,
                          effects=[], is_active=True))
    people = 0 if seed % 2 else 3
    state = dict(hex_radius=6, tile_resources=tiles, groups=[
        dict(name="terran", resources=dict(people=people, crystal=0), units=units[:4]),
        dict(name="zerg", resources=dict(people=people), units=units[4:])])
    if command:
        # Four times the displacement between deployment centroids. Maximize
        # the axial dot product in canonical tie order, without rounding.
        q, r = (sum(axis[:4]) - 2 * sum(axis[4:]) for axis in zip(*cells))
        directions = [(1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1)]
        x, y = max(directions, key=lambda d: d[0]*(2*q+r) + d[1]*(2*r+q))
        state["command_hexes"] = dict(terran=[6*x, 6*y], zerg=[-6*x, -6*y])
    return state


def geometry(seed):
    """Exclude reused deployments across objectives, including historical starts."""
    return _geometry(_initial(seed))


def _geometry(state):
    # Axial dihedral symmetries, ignoring labels, resource amounts and starting stores.
    units = [u["cell"] for g in state["groups"] for u in g["units"]]
    tiles = [tuple(map(int, cell.split(","))) for cell in state["tile_resources"]]
    transforms = []
    for _ in range(6):
        for flip in (False, True):
            transforms.append(tuple(tuple(sorted((y, x) if flip else (x, y) for x, y in cells))
                                    for cells in (units, tiles)))
        units, tiles = ([(x+y, -x) for x, y in cells] for cells in (units, tiles))
    return min(transforms)


class TransferSuite:
    def __init__(self, *, command=False):
        self.command = command
        self.identity = COMMAND_IDENTITY if command else IDENTITY
        self.public = dict(self.identity, map_profile="public_command_rehearsal" if command else "public_rehearsal")
        self._request = {"map_profile": COMMAND_IDENTITY["map_profile"]} if command else {}
        self._seen = {}

    def inspect(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with (folder / "inspect.log").open("w") as log:
                installed = _invoke(folder, "godot", time.monotonic()+10, log, "identity", **self._request)
        if digest(installed) != digest(dict(suite=self.identity, roster=roster()["terran"], cap=CAP)):
            raise ValueError("installed suite, rules or roster mismatch")
        return installed["suite"]

    def rehearse(self, folder, *, multi_turn=False):
        """Exposed test pairs only. Cannot produce confirmation evidence."""
        godot = ai_cli.godot()
        with (folder / "process.log").open("w") as log:
            seed = 104 if multi_turn else 102
            manifest, traces = self._pair(folder, godot, "public", seed, 45, log, public=True)
        # Exercise the same downstream verifier without relabelling a public
        # opening, manufacturing an approval, or touching a persistent ledger.
        import confirmation
        plan = {role: dict(name=arm, own=4, replies=4) for role, arm in zip(ROLES, ARMS)}
        observed = dict(rules_version="public", plan=plan)
        benchmark = self.public
        confirmation._pair(seed, 0, manifest, traces, observed, benchmark, {})
        return manifest, traces

    def play(self, path, folder, godot, revision, remaining_seconds, log):
        plan = json.loads(path.read_text())
        seed, = plan["seeds"]
        if (type(seed) is not int or not 0 < seed < 2**31 or godot != "godot"
                or revision != clean_revision() or plan["benchmark"] != IDENTITY["benchmark"]
                or plan["comparison"] != "search" or plan["repeats"] != 1 or plan["game_cap"] != 2
                or any(plan[role] != dict(name=arm, own=4, replies=4) for role, arm in zip(ROLES, ARMS))):
            raise ValueError("unsupported pair")
        return self._pair(folder, godot, revision, seed, remaining_seconds, log, public=False)

    def _pair(self, folder, godot, revision, seed, seconds, log, *, public):
        deadline = time.monotonic() + seconds
        initial = _initial(seed, command=self.command)
        if not public and any(_geometry(initial) == geometry(s) for s in range(101, 107)):
            raise ValueError("exposed public geometry")
        if self._seen.setdefault(_geometry(initial), seed) != seed:
            raise ValueError("duplicate opening geometry")
        pair = _invoke(folder, godot, deadline, log, "rehearse" if public else "play", seed=seed, **self._request)
        return self._verify(folder, godot, deadline, log, pair, seed, revision, public)

    def replay_saved(self, folder, *, public=False):
        """Rebuild a saved pair in a fresh process. Never dispatch planning on replay."""
        pair = json.loads((folder / ("rehearse.json" if public else "play.json")).read_bytes())
        revision = "public" if public else clean_revision()
        godot = ai_cli.godot() if public else "godot"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            with (work / "process.log").open("w") as log:
                return self._verify(work, godot, time.monotonic()+60, log, pair, pair["seed"], revision, public)

    def _verify(self, folder, godot, deadline, log, pair, seed, revision, public):
        identity = self.public if public else self.identity
        expected = dict(seed=seed, suite=identity, cap=(1 if seed == 102 else 3) if public else CAP, roster=roster()["terran"],
                        initial=_initial(seed, command=self.command), family=FAMILIES[seed % 3])
        if digest({k: v for k, v in pair.items() if k != "games"}) != digest(expected):
            raise ValueError("unexpected opening, rules or policies")
        result = _invoke(folder, godot, deadline, log, "recheck" if public else "replay", seed=seed, record=pair, **self._request)
        if result != {"verified": True}:
            raise ValueError("replay failed")
        return _evidence(pair, revision)


def _evidence(pair, revision, profiles=ARMS):
    manifest = dict(pair["suite"], code_revision=revision, rules_version=revision, games=[])
    traces = []
    seed = pair["seed"]
    pair_id = f"{pair['family']}-s{seed}"
    if len(pair["games"]) != 2:
        raise ValueError("missing mirrored pair")
    for side, other, entry in zip(SIDES, reversed(SIDES), pair["games"]):
        history = entry["history"]
        if (entry["challenger_group"] != side or entry["champion_group"] != other
                or not history or digest(history[0]["state_before"]) != digest(pair["initial"])):
            raise ValueError("invalid seats or start")
        winner = entry["winner_group"]
        agent = {side: "challenger", other: "champion", "": "draw" if entry["status"] == "terminal" else "unresolved"}
        trace = dict(game_id=f"{pair_id}-challenger-{side}", pair_id=pair_id, winner_agent=agent[winner])
        game = dict(trace, valid=True, base_scenario_id=pair["family"], scenario_seed=seed,
                    start_sha256=digest(pair["initial"]), turns_played=len(history), max_turns=pair["cap"],
                    winner_group=winner, status=entry["status"], final_alive_counts=history[-1]["alive_after"],
                    termination_reason=entry["termination_reason"])
        for role, faction, profile in zip(ROLES, (other, side), profiles):
            manifest[role + "_settings"] = pair["roster"][profile]["settings"]
            manifest[role + "_profile"] = profile
            sims = sum(turn[faction + "_search_simulations"] for turn in history)
            key = role + "_search_simulations"
            manifest[key] = manifest.get(key, 0) + sims
            game[role + "_group"] = faction
            game[role + "_search"] = dict(decisions=len(history), simulations=sims)
        manifest["games"].append(game)
        traces.append(dict(trace, history=history, decision_times_ms=[t["decision_times_ms"] for t in history]))
    manifest["counts"] = Counter(g["winner_agent"] for g in manifest["games"])
    manifest["termination_counts"] = Counter(g["termination_reason"] for g in manifest["games"])
    return manifest, traces
