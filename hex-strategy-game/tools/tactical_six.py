"""Public, fixed tactical Command pairs. No sealed or promotion interface."""
import json
from pathlib import Path
import tempfile
import time

from economy_transfer import CAP, SIDES, _evidence, _invoke
from full_game_dev import digest
from sentinel_screen import ARMS, roster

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
    return initial_from_cells(DEPLOYMENTS[seed])


def initial_from_cells(cells):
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
    profiles = ARMS
    identity = IDENTITY
    fixture_identity = FIXTURE

    def _case(self, seed):
        return dict(seed=seed, family=_formation(seed), initial=_initial(seed))

    def _request(self, seed):
        _formation(seed)
        return dict(seed=seed, map_profile=self.identity["map_profile"])

    def rehearse(self, folder, godot, seed, *, remaining_seconds=45):
        with (folder / "process.log").open("x") as log:
            return self._pair(folder, godot, "fixture", seed, min(45, remaining_seconds), log, fixture=True)

    def play_pair(self, folder, godot, revision, seed, remaining_seconds, log):
        return self._pair(folder, godot, revision, seed, remaining_seconds, log, fixture=False)

    def replay_saved(self, folder, godot, revision, remaining_seconds, log, *, fixture=False):
        deadline = time.monotonic() + remaining_seconds
        record = (folder / ("rehearse.json" if fixture else "play.json")).read_text(encoding="utf-8")
        pair = json.loads(record)
        if not isinstance(pair, dict) or "seed" not in pair:
            raise ValueError("missing tactical opening seed")
        with tempfile.TemporaryDirectory() as temp:
            return self._verify(Path(temp), godot, deadline, log, record, pair["seed"], revision, fixture)

    def _pair(self, folder, godot, revision, seed, seconds, log, *, fixture):
        deadline = time.monotonic() + seconds
        record = _invoke(folder, godot, deadline, log, "rehearse" if fixture else "play",
                         raw_output=True, **self._request(seed))
        return self._verify(folder, godot, deadline, log, record, seed, revision, fixture)

    def _roster(self):
        return {p: roster()["terran"][p] for p in self.profiles}

    def _verify(self, folder, godot, deadline, log, record, seed, revision, fixture):
        pair = json.loads(record)
        json.dumps(pair, allow_nan=False)  # Reject non-finite values before embedding raw JSON.
        expected = dict(suite=self.fixture_identity if fixture else self.identity, cap=1 if fixture else CAP,
                        **self._case(seed), roster=self._roster())
        if digest({k: v for k, v in pair.items() if k != "games"}) != digest(expected):
            raise ValueError("unexpected tactical formation, rules or policies")
        result = _invoke(folder, godot, deadline, log, "recheck" if fixture else "replay",
                         **self._request(seed), record_json=record)
        if result != {"verified": True}:
            raise ValueError("tactical replay failed")
        return _evidence(pair, revision, self.profiles)
