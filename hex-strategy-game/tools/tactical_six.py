"""Public, fixed tactical Command pairs. No sealed or promotion interface."""
import json
from pathlib import Path
import tempfile
import time

from economy_transfer import CAP, SIDES, _evidence, _invoke
from full_game_dev import digest
from sentinel_screen import roster

IDENTITY = dict(benchmark="public_tactical_command", map_profile="tactical_six_v1", arena_suite_version=1)
FIXTURE = dict(IDENTITY, map_profile="tactical_six_fixture")
FAMILIES = {1: "contact", 2: "column", 3: "pincer", 4: "echelon", 5: "screen", 6: "reserve"}
# Independently reconstruct the public starts to check the worker's output.
DEPLOYMENTS = {
    1: [(1, 0), (2, -1), (2, 0)],
    2: [(2, 0), (3, 0), (4, 0)],
    3: [(2, -3), (1, 3), (3, 0)],
    4: [(1, 1), (3, -1), (5, -2)],
    5: [(3, -2), (3, 2), (2, 0)],
    6: [(1, -1), (2, 1), (5, 0)],
}


def _formation(seed):
    if type(seed) is not int or seed not in FAMILIES:
        raise ValueError("unknown tactical formation")
    return FAMILIES[seed]


def _initial(seed):
    cells = DEPLOYMENTS[seed]
    units = []
    for i, (name, health, energy) in enumerate([
            ("marine", 4, 0), ("scout", 2, 0), ("excavator", 2, 3),
            ("zergling", 3, 0), ("hydralisk", 2, 0), ("shardling", 4, 0)]):
        x, y = cells[i % 3]
        units.append(dict(unit_id=i+1, def_path=f"res://src/unit/definitions/{name}.tres",
                          cell=[x, y] if i < 3 else [-x, -y], health=health, max_health=health,
                          energy=energy, max_energy=energy, effects=[], is_active=True))
    return dict(hex_radius=6, tile_resources={}, command_hexes=dict(terran=[6, 0], zerg=[-6, 0]),
                groups=[dict(name="terran", resources={}, units=units[:3]),
                        dict(name="zerg", resources={}, units=units[3:])])


class TacticalSuite:
    def rehearse(self, folder, godot, seed):
        with (folder / "process.log").open("x") as log:
            return self._pair(folder, godot, "fixture", seed, 45, log, fixture=True)

    def play_pair(self, folder, godot, revision, seed, remaining_seconds, log):
        return self._pair(folder, godot, revision, seed, remaining_seconds, log, fixture=False)

    def replay_saved(self, folder, godot, revision, remaining_seconds, log, *, fixture=False):
        deadline = time.monotonic() + remaining_seconds
        pair = json.loads((folder / ("rehearse.json" if fixture else "play.json")).read_bytes())
        with tempfile.TemporaryDirectory() as temp:
            return self._verify(Path(temp), godot, deadline, log, pair, pair["seed"], revision, fixture)

    def _pair(self, folder, godot, revision, seed, seconds, log, *, fixture):
        deadline = time.monotonic() + seconds
        _formation(seed)
        pair = _invoke(folder, godot, deadline, log, "rehearse" if fixture else "play",
                       seed=seed, map_profile=IDENTITY["map_profile"])
        return self._verify(folder, godot, deadline, log, pair, seed, revision, fixture)

    def _verify(self, folder, godot, deadline, log, pair, seed, revision, fixture):
        expected = dict(suite=FIXTURE if fixture else IDENTITY, cap=1 if fixture else CAP,
                        seed=seed, family=_formation(seed), initial=_initial(seed), roster=roster()["terran"])
        if digest({k: v for k, v in pair.items() if k != "games"}) != digest(expected):
            raise ValueError("unexpected tactical formation, rules or policies")
        result = _invoke(folder, godot, deadline, log, "recheck" if fixture else "replay",
                         seed=seed, map_profile=IDENTITY["map_profile"], record=pair)
        if result != {"verified": True}:
            raise ValueError("tactical replay failed")
        return _evidence(pair, revision)
