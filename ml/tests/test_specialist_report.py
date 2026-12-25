import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import specialist_report as screen


class SpecialistReportTest(unittest.TestCase):
    def test_counts_turn_limits_separately_and_flags_material_regressions(self):
        games = [{"control": "W", "trial": "U"}] + [{"control": "D", "trial": "D"}] * 19
        self.assertEqual(screen.summary(games), "1/19/0/0 → 0/19/0/1 (−5.0)")
        self.assertEqual(screen.summary(games[:2]), "1/1/0/0 → 0/1/0/1 (−50.0) ⚠")

    def test_retreat_counts_moves_away_from_all_close_enemies(self):
        turn = {
            "state_before": {"groups": [
                {"name": "zerg", "units": [{"unit_id": 1, "cell": [0, 0], "health": 1}]},
                {"name": "terran", "units": [
                    {"unit_id": 2, "cell": [1, 0], "health": 1},
                    {"unit_id": 3, "cell": [0, 1], "health": 1}]}]},
            "zerg_actions": [{"unit_id": 1, "path": [[-1, 0]], "end_point": [-1, 0]}]}
        self.assertEqual(screen.retreats(turn, "zerg"), 1)
        turn["zerg_actions"][0].update(path=[[-1, 1]], end_point=[-1, 1])
        self.assertEqual(screen.retreats(turn, "zerg"), 0)
