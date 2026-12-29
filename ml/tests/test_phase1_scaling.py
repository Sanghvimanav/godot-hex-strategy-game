import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from tactical_audit import decision_id


def example(turn, seed=10012):
    row = dict(state=dict(observer_group="terran", turn_number=turn), inputs={}, turn=turn,
               labels=dict(proposal=dict(plans=[dict(actions=[dict(unit_id=1)])], selected_rank=0)),
               source=dict(seed=seed, arm="reference", perspective_group="terran", turn=turn))
    return dict(row, row_id=decision_id(row))


class Scaling(unittest.TestCase):
    def test_freeze_only_complete_nested_tiers_of_distinct_generated_examples(self):
        from phase1_scaling import freeze
        rows = [example(i) for i in range(1, 1001)]
        repeated = dict(rows[0], source=dict(rows[0]["source"], arm="explore"))
        tiers = freeze(rows + [repeated], [example(0, 10013)], {10012})
        self.assertEqual(list(tiers), [178, 1000])
        self.assertEqual(tiers[178], tiers[1000][:178])
        self.assertEqual({r["row_id"] for r in tiers[1000]}, {r["row_id"] for r in rows})
        self.assertEqual(freeze(rows[::-1], [example(0, 10013)], {10012}), tiers)
        self.assertEqual(list(freeze(rows[1:] + [rows[-1]], [example(0, 10013)], {10012})), [178])
        for invalid in [dict(rows[0], rotation=2), example(0),
                        dict(rows[0], source=dict(rows[0]["source"], arm="narrow")),
                        dict(rows[0], source=dict(rows[0]["source"], seed=20001))]:
            with self.assertRaises(ValueError):
                freeze([invalid], [example(0, 10013)], {10012})

    def test_freeze_excludes_held_seeds_across_turns_and_historical_game_ids(self):
        from phase1_scaling import freeze
        for source in [dict(seed=10012), dict(game_id="vanguard-s10012-challenger-zerg"),
                       dict(game_id="broken-s10012-"), {}, dict(seed=True),
                       dict(seed=10013, game_id="vanguard-s10012-challenger-terran")]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                freeze([example(1)], [dict(example(2), source=source)], {10012})
        historical = dict(example(2), source=dict(game_id="back_line-s10013-challenger-terran"))
        self.assertEqual(freeze([example(1)], [historical], {10012}), {})

    def test_first_competence_requires_both_metrics_and_can_precede_best(self):
        from phase1_scaling import summarize
        curve = {str(step): dict(held=dict(loss=loss, accuracy=accuracy), seconds=step/2)
                 for step, loss, accuracy in [(3, 1.9, .25), (25, 2.1, .4), (50, 2., .30),
                                              (100, 1.8, .35), (200, 2.2, .33)]}
        self.assertIsNone(summarize({"3": curve["3"]})["competence"])
        self.assertEqual(summarize(curve), dict(competence=dict(update=50, seconds=25),
                                                best_loss_update=100, best_accuracy_update=25))

    def test_extension_preserves_entire_prior_order_even_when_new_hashes_sort_first(self):
        from phase1_scaling import freeze
        previous = [example(i) for i in range(1, 201)]
        additions = [example(i) for i in range(201, 1001)]
        old = sorted(previous, key=lambda r: r["row_id"])
        tiers = freeze(previous + additions, [example(0, 10013)], {10012},
                       prefix=[r["row_id"] for r in old])
        self.assertEqual(tiers[1000][:200], old)
        self.assertEqual(tiers[178], old[:178])
        with self.assertRaises(ValueError):
            freeze(additions, [example(0, 10013)], {10012}, prefix=[old[0]["row_id"]])
        with self.assertRaises(ValueError):
            freeze(previous, [example(0, 10013)], {10012}, prefix=[old[0]["row_id"]] * 2)
