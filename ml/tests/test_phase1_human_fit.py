"""Read-only diagnostics on synthetic decisions."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))


class HumanFit(unittest.TestCase):
    def test_single_demo_repeats_four_times_without_adding_distinct_rows(self):
        from phase1_human_fit import exposure

        teachers = [dict(labels=dict(proposal=dict(plans=[dict(actions=[{}])], selected_rank=0)))
                    for _ in range(16)]
        demo = dict(teachers[0], seed=1)
        result = exposure(teachers, [demo], steps=1)
        self.assertEqual(result["control"]["unique"], 16)
        self.assertEqual(result["teacher"]["unique"], 12)
        self.assertEqual(result["families"], [dict(rows=1, draws=4, unique=1, actors=4)])

    def test_tactical_hits_require_exact_action_even_with_same_ability(self):
        from phase1_human_fit import tactics
        from ml.tests.test_phase1_score import example
        import spatial_policy as sp

        net = sp._model(225, True)
        net.load_state_dict({k: v.zero_() for k, v in net.state_dict().items()})
        result = tactics(net, [example("terran", [1, 2])])
        self.assertEqual(result["shot"], dict(targets=2, correct=1, predicted=2))

    def test_changed_demonstrations_fail_before_trace_lookup(self):
        import tempfile
        from phase1_human_fit import practice_rows

        with tempfile.TemporaryDirectory() as folder:
            snapshot = Path(folder) / "snapshot.json"
            snapshot.write_text("{}")
            with self.assertRaisesRegex(ValueError, "snapshot"):
                practice_rows(snapshot, dict(human_sha256="wrong"), [])
