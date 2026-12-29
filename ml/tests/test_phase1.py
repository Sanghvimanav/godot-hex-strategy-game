import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))

from phase1_demos import canonical, collect
from phase1_fit import team


class Demonstrations(unittest.TestCase):
    def test_only_known_attack_paths_can_be_normalized(self):
        for key in ("attack_ray", "attack_hydralisk", "move_short", "fast_move"):
            recorded = dict(action_key=key, unit_id=3, path=[[1, 0]], end_point=[2, 0])
            current = dict(recorded, path=[])
            self.assertEqual(canonical(recorded, [current]), current if key.startswith("attack") else recorded)
            self.assertEqual(canonical(recorded, [dict(current, end_point=[1, 0])]), recorded)

    @patch("phase1_demos.encode")
    def test_private_rows_drop_duplicates_and_reject_illegal_labels(self, encode):
        order = dict(unit_id=1, path=[], end_point=[1, 1], action_key="reload")
        labels = {("a", 1): [order], ("b", 1): [order], ("c", 1): [dict(order, unit_id=2)],
                  ("d", 1): [dict(order, end_point=[3, 3])]}
        views = [dict(id=k, turn=1, inputs=dict(legal_actions=[order]), state={}) for k in "abcd"]
        result = collect(views, labels, dict.fromkeys("abcd", 1701))
        self.assertEqual(result["rejected"], dict(duplicate=1, incomplete_or_empty=1, illegal=1))
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(team(next(iter(result["rows"].values()))), [order])
        encode.assert_called_with({}, dict(legal_actions=[order]), 1)
