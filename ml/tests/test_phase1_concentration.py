"""Invented pooled decisions only."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game" / "tools"))
from tactical_audit import decision_id
from phase1_concentration import summarize_concentration


def decision(turn, side, seed, arm="reference"):
    action = dict(unit_id=1, kind="wait")
    proposal = dict(selected_rank=0, plans=[dict(actions=[action])])
    row = dict(state=dict(observer_group=side, turn=turn), inputs=dict(legal_actions=[action]),
               turn=turn, labels=dict(proposal=proposal),
               source=dict(perspective_group=side, seed=seed, arm=arm, turn=turn))
    return dict(row, row_id=decision_id(row))


class ConcentrationTest(unittest.TestCase):
    def test_equal_totals_and_side_counts_can_hide_different_game_counts(self):
        def pool(seeds):
            rows = [decision(i // 2 + 1, ("terran", "zerg")[i % 2], seed)
                    for i, seed in enumerate(seeds)]
            return {row["row_id"]: row for row in rows}.values()

        self.assertEqual(summarize_concentration(pool([11, 11, 11, 11, 11, 22])),
                         dict(largest=5, total=6))
        self.assertEqual(summarize_concentration(pool([11, 11, 11, 22, 22, 22])),
                         dict(largest=3, total=6))

    def test_requires_unique_matching_supervised_decision_ids(self):
        first = decision(1, "terran", 11)
        other_game = decision(1, "terran", 22)
        mismatched = dict(decision(2, "zerg", 11), row_id=first["row_id"])
        fallback = dict(first, labels=dict(proposal=None), row_id=None)
        for case, rows in [("duplicate", [first, other_game]), ("mismatch", [mismatched]),
                           ("unsupervised", [fallback])]:
            with self.subTest(case=case), self.assertRaises(ValueError):
                summarize_concentration(rows)

    def test_requires_complete_pooled_provenance(self):
        row = decision(2, "terran", 11)
        source = row["source"]
        for field in ("arm", "seed", "turn", "perspective_group"):
            incomplete = {k: v for k, v in source.items() if k != field}
            with self.subTest(field=field), self.assertRaises(ValueError):
                summarize_concentration([dict(row, source=incomplete)])
        for invalid in [dict(arm="narrow"), dict(seed=True), dict(turn=0),
                        dict(perspective_group="unknown")]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                summarize_concentration([dict(row, source={**source, **invalid})])
        with self.assertRaises(ValueError):
            summarize_concentration([{k: v for k, v in row.items() if k != "source"}])

    def test_same_seed_in_different_arms_counts_separately_in_either_order(self):
        rows = [decision(1, "terran", 11), decision(1, "zerg", 11),
                decision(2, "terran", 11, "explore")]
        self.assertEqual(summarize_concentration(rows), dict(largest=2, total=3))
        self.assertEqual(summarize_concentration(reversed(rows)), dict(largest=2, total=3))

    def test_empty_pool(self):
        self.assertEqual(summarize_concentration([]), dict(largest=0, total=0))
