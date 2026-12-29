"""Phase 1 frame checks use synthetic observations only."""
import math
import unittest

from ml.tests.test_phase1_score import example
import spatial_policy as sp


class Rotation(unittest.TestCase):
    def test_all_frames_restore_paths_effects_commands_and_teacher_labels(self):
        from phase1_rotation import verify_frames

        row = example("terran", [2, 1])
        inputs = row["inputs"]
        dash = dict(unit_id=0, action_key="dash", path=[[1, -1], [2, -1]], end_point=[2, -1])
        inputs["legal_actions"].insert(1, dash)
        actions = inputs["capabilities"]["0"]["actions"]
        actions["dash"] = dict(key="dash", type="move", max_range=2)
        actions["shot"]["area_of_effect"] = dict(directions=[2], distance=1)
        row["state"]["groups"][0]["units"][1]["effects"] = [dict(kind="Stun", duration=1)]
        for k, expected in enumerate([(2, -1), (1, -2), (-1, -1), (-2, 1), (-1, 2), (1, 1)]):
            board = sp.encode(row["state"], inputs, 1, rotation=k)
            self.assertEqual(board.cells[board.options[1].target], expected)
            self.assertEqual(board.order(1), dash)
            self.assertTrue(board.options[0].area)
        self.assertEqual(verify_frames([row]), dict(decisions=1, orders=4, targets=2))

    def test_equal_weight_per_decision_even_with_different_team_sizes(self):
        from phase1_rotation import frame_scores

        model = sp._model(225, True)
        model.load_state_dict({k: v.zero_() for k, v in model.state_dict().items()})
        rows = [dict(example("terran", [1, 1]), row_id="a"), dict(example("zerg", [2]), row_id="b")]
        scores = frame_scores(model, rows)
        self.assertEqual(len(scores), 6)
        for frame in scores:
            self.assertEqual(frame["decisions"], 2)
            self.assertAlmostEqual(frame["loss"], math.log(2) / 2)
            self.assertEqual(frame["accuracy"], 0.5)
            self.assertAlmostEqual(frame["actor"]["accuracy"], 2 / 3)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            frame_scores(model, rows + rows)
