"""Private, offline V2.2A opening preflight. Never dispatches games."""
from dataclasses import dataclass, field
from functools import cache

from economy_transfer import _geometry
from full_game_dev import digest
from tactical_openings import opening, seeds

POOLS = ("training", "development", "diagnostic", "selection", "v22")
# Public six are already absent from both generated catalogues. Exclude
# rehearsals, calibration and comparison even without extra local exposures.
_EXPOSED = {10001, 10002, 10004, 20001, 20201, 20202, 20301, 20302, 20303, 20304, 20307, 20308}


@cache
def _eligible(pool):
    return frozenset(opening(seed)["geometry_sha256"] for seed in seeds(pool) if seed not in _EXPOSED)


def opening_family(initial):
    """Use the tactical catalogue's unlabeled dihedral geometry."""
    try:
        groups = initial["groups"]
        if (initial["tile_resources"] != {} or len(groups) != 2
                or any(len(group["units"]) != 3 for group in groups)):
            raise ValueError
        cells = [unit["cell"] for group in groups for unit in group["units"]]
        radius = initial["hex_radius"]
        if (type(radius) is not int or radius <= 0
                or any(type(q) is not int or type(r) is not int or max(abs(q), abs(r), abs(q+r)) > radius
                       for q, r in cells)
                or len(set(map(tuple, cells))) != 6):
            raise ValueError
        return digest(_geometry(initial))
    except (KeyError, TypeError, ValueError):
        raise ValueError("invalid tactical opening geometry") from None


@dataclass(frozen=True)
class _Reservation:
    _families: tuple[frozenset[str], ...] = field(repr=False)

    def summary(self):
        return dict(zip(POOLS, map(len, self._families)))

    def require(self, pool, initial):
        family = opening_family(initial)
        if pool not in POOLS or family not in self._families[POOLS.index(pool)]:
            raise ValueError("opening outside reserved pool")
        return family


def _groups(records, names, label):
    try:
        if not isinstance(records, dict) or set(records) != set(names):
            raise ValueError
        if any(not isinstance(rows, (tuple, list)) for rows in records.values()):
            raise ValueError
        return tuple(frozenset(map(opening_family, records[name])) for name in names)
    except ValueError:
        raise ValueError(f"missing or invalid opening {label}") from None


def reserve_openings(pools, history, *, counts=None):
    """Validate a complete private allocation against additional local history.

    Both mappings contain sequences of tactical initial states. Supply every
    history category even if empty. Optional counts are exact family quotas.
    Retain inputs privately between calls. Only summary() is public-safe.
    """
    practice = []
    if isinstance(history, dict):
        history = history.copy()
        practice = history.pop("practice", [])
    prior = _groups(history, ("rehearsal", "calibration", "comparison", "reserved"), "history")
    families = _groups(pools, POOLS, "allocation")
    if not all(families):
        raise ValueError("empty opening allocation")
    seen = set()
    for pool in families:
        if seen.intersection(pool):
            raise ValueError("opening overlap across pools")
        seen.update(pool)
    if any(seen.intersection(group) for group in prior):
        raise ValueError("previously exposed or reserved opening")
    if not families[0] <= _eligible("training") or not (seen - families[0]) <= _eligible("validation"):
        raise ValueError("exposed or ineligible catalogue geometry")
    if not isinstance(practice, list):
        raise ValueError("invalid practice ancestry")
    if practice:
        from phase1_demos import check_independent
        # Catalogue initial states lack metadata. Recover seeds by geometry
        # even when the allocation uses a transformed or relabeled state.
        independent = seen - families[0]
        cases = [dict(opening(seed)["initial"], arena_metadata=dict(scenario_seed=seed))
                 for seed in seeds("validation") if opening(seed)["geometry_sha256"] in independent]
        for snapshot in practice:
            check_independent(snapshot, cases)
    plan = _Reservation(families)
    if counts is not None and (counts != plan.summary() or any(type(n) is not int for n in counts.values())):
        raise ValueError("opening pool exhausted or allocation does not match requested counts")
    return plan
