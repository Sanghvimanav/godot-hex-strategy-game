"""Synthetic, offline dry runs. No private reservations or game dispatch."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from tactical_openings import opening
import tactical_reservations as reservations


def start(seed):
    return opening(seed)["initial"]


def disguise(initial):
    state = deepcopy(initial)
    state["groups"].reverse()
    for group in state["groups"]:
        group["units"].reverse()
        for unit in group["units"]:
            q, r = unit["cell"]
            unit.update(cell=[-q, q+r], unit_id=100-unit["unit_id"], def_path="relabeled")
    return state


class ReservationTest(unittest.TestCase):
    def test_family_matches_catalogue_across_reflection_rotation_and_relabeling(self):
        case = opening(10201)
        mirrored = disguise(case["initial"])
        self.assertEqual(reservations.opening_family(mirrored), case["geometry_sha256"])
        for group in mirrored["groups"]:
            for unit in group["units"]:
                q, r = unit["cell"]
                unit["cell"] = [q+r, -q]
        self.assertEqual(reservations.opening_family(mirrored), case["geometry_sha256"])

    def setUp(self):
        self.pools = dict(training=[start(10201)], development=[start(20011)],
                          diagnostic=[start(20012)], selection=[start(20013)], v22=[start(20014)])
        self.history = dict(rehearsal=[], calibration=[], comparison=[], reserved=[])

    def test_private_dry_run_groups_repeats_and_binds_training_membership(self):
        self.pools["training"] += [start(10202), disguise(start(10201)), start(10201)]
        plan = reservations.reserve_openings(self.pools, self.history)
        self.pools["training"].reverse()
        self.assertEqual(plan, reservations.reserve_openings(self.pools, self.history))
        self.assertEqual(plan.summary(), dict(training=2, development=1, diagnostic=1, selection=1, v22=1))
        self.assertNotIn(opening(20014)["geometry_sha256"], repr(plan))
        self.assertEqual(plan.require("training", disguise(start(10202))), opening(10202)["geometry_sha256"])
        for seed in (10203, 20011, 20012, 20013, 20014):
            with self.assertRaises(ValueError):
                plan.require("training", start(seed))

    def test_relabeling_a_reserved_opening_cannot_cross_pools(self):
        for pool in ("training", "development", "diagnostic", "selection"):
            with self.subTest(pool=pool), self.assertRaisesRegex(ValueError, "overlap"):
                reservations.reserve_openings(dict(self.pools, **{pool: [disguise(start(20014))]}),
                                              self.history)

    def test_incomplete_history_or_missing_allocation_fails_closed(self):
        for key in self.history:
            history = self.history.copy()
            del history[key]
            with self.assertRaisesRegex(ValueError, "history"):
                reservations.reserve_openings(self.pools, history)
        for history in (None, {}, dict(self.history, reserved=None), dict(self.history, comparison=[{}])):
            with self.assertRaisesRegex(ValueError, "history"):
                reservations.reserve_openings(self.pools, history)
        for pools in ({}, dict(self.pools, v22=[]), dict(self.pools, unknown=[])):
            with self.assertRaisesRegex(ValueError, "allocation"):
                reservations.reserve_openings(pools, self.history)

    def test_history_excludes_transformed_exposures_and_previous_reservations(self):
        for key in self.history:
            history = dict(self.history, **{key: [disguise(start(20014))]})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "exposed"):
                reservations.reserve_openings(self.pools, history)

    def test_known_exposures_and_wrong_catalogue_cannot_be_reclassified(self):
        from tactical_six import DEPLOYMENTS, initial_from_cells

        blocked = [initial_from_cells(cells) for cells in DEPLOYMENTS.values()]
        blocked.extend(start(seed) for seed in (10001, 10002, 10004, 10202, 20001, 20201, 20202,
                                               20301, 20302, 20303, 20304, 20307, 20308))
        for state in blocked:
            with self.assertRaises(ValueError):
                reservations.reserve_openings(dict(self.pools, selection=[disguise(state)]), self.history)
        with self.assertRaises(ValueError):
            reservations.reserve_openings(dict(self.pools, training=[start(20015)]), self.history)

    def test_exhaustion_counts_distinct_families_and_never_borrows_from_v22(self):
        self.pools["selection"] *= 2
        counts = dict(training=1, development=1, diagnostic=1, selection=2, v22=1)
        with self.assertRaisesRegex(ValueError, "exhausted"):
            reservations.reserve_openings(self.pools, self.history, counts=counts)
        self.pools["selection"].append(start(20015))
        plan = reservations.reserve_openings(self.pools, self.history, counts=counts)
        self.assertEqual(plan.summary(), counts)

    def test_malformed_geometry_cannot_bypass_exposure_check(self):
        for invalid in ({"groups": [], "tile_resources": {}}, start(20014)):
            if invalid["groups"]:
                invalid["groups"][0]["units"][0]["cell"][0] = 1.0
            with self.assertRaisesRegex(ValueError, "history"):
                reservations.reserve_openings(self.pools, dict(self.history, comparison=[invalid]))

    def test_off_board_history_is_not_evidence_of_freshness(self):
        broken = start(20014)
        broken["groups"][1]["units"][1]["cell"] = [5, 5]
        with self.assertRaisesRegex(ValueError, "history"):
            reservations.reserve_openings(self.pools, dict(self.history, reserved=[broken]))
