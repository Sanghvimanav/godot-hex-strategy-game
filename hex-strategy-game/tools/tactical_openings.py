"""Seeded mirrored 3v3 Command openings with held-out deployment families."""
from functools import cache
from itertools import combinations

from economy_transfer import _geometry
from full_game_dev import digest
from tactical_six import DEPLOYMENTS, TacticalSuite, initial_from_cells

BASE = {"training": 10001, "validation": 20001}


@cache
def _catalogue():
    # Each entry represents all twelve board symmetries, ignoring unit labels.
    seen = {_geometry(initial_from_cells(cells)) for cells in DEPLOYMENTS.values()}
    pools = {name: [] for name in BASE}
    half = [(q, r) for q in range(1, 6) for r in range(-5, 6 - q)]
    for cells in combinations(half, 3):
        # Keep the Command axis unambiguous for the shared deployment rule.
        q, r = map(sum, zip(*cells))
        if q + 2*r <= 0 or r >= q:
            continue
        geometry = _geometry(initial_from_cells(cells))
        if geometry in seen:
            continue
        seen.add(geometry)
        radii = [max(x, abs(y), abs(x+y)) for x, y in cells]
        if min(radii) == 2:
            pool = "validation"
            family = "deep_wing" if max(radii) == 5 else "midfield"
        else:
            pool = "training"
            family = "vanguard" if min(radii) == 1 else "back_line"
        key = digest(geometry)
        # Deterministically vary which unit leads, without reusing a geometry.
        deployment = sorted(cells, key=lambda cell: digest([key, cell]))
        pools[pool].append((key, family, deployment))
    return {name: sorted(rows) for name, rows in pools.items()}


def seeds(pool):
    """Finite seed ranges. Exhaustion never wraps to another deployment."""
    return range(BASE[pool], BASE[pool] + len(_catalogue()[pool]))


def opening(seed):
    if type(seed) is int:
        for pool in BASE:
            if seed in seeds(pool):
                key, family, cells = _catalogue()[pool][seed - BASE[pool]]
                return dict(seed=seed, pool=pool, family=family, geometry_sha256=key,
                            initial=initial_from_cells(cells))
    raise ValueError("unknown generated tactical opening")


def reserve(training, validation):
    """Validate a complete reservation, including prior allocations when extending it."""
    cases = []
    seen = set()
    for pool, requested in (("training", training), ("validation", validation)):
        for seed in requested:
            case = opening(seed)
            if case["pool"] != pool or case["geometry_sha256"] in seen:
                raise ValueError("wrong family pool or repeated tactical geometry")
            seen.add(case["geometry_sha256"])
            cases.append(case)
    return cases


class TacticalPairs(TacticalSuite):
    identity = dict(benchmark="learning_tactical_command", map_profile="tactical_generated_v1",
                    arena_suite_version=1)
    fixture_identity = dict(identity, map_profile="tactical_generated_fixture")

    def _case(self, seed):
        return opening(seed)

    def _request(self, seed):
        case = opening(seed)
        units = case.pop("initial")["groups"][0]["units"]
        case.pop("seed")
        return dict(seed=seed, map_profile=self.identity["map_profile"],
                    deployment=dict(case, cells=[u["cell"] for u in units]))
