import sys
import json
import tempfile
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import specialist_report as screen


class SpecialistReportTest(unittest.TestCase):
    def test_rejects_mixed_revisions_and_tested_policies_before_aggregation(self):
        fixture = Path(__file__).resolve().parents[2] / "docs/ai/t06/exp-t06-handwritten/manifest.json"
        template = json.loads(fixture.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ("a", "b", "c", "d")]
            for path in paths:
                path.mkdir()
            for index, field, changed in [(2, "code_revision", "b" * 40),
                                          (2, "challenger_profile", "other"),
                                          (3, "challenger_settings", {"selective_depth": True})]:
                with self.subTest(field=field):
                    for i, path in enumerate(paths):
                        manifest = dict(template, challenger_profile=("control", "trial")[i % 2])
                        if i == index:
                            manifest[field] = changed
                        (path / "manifest.json").write_text(json.dumps(manifest))
                    with self.assertRaisesRegex(ValueError, "incompatible screening"):
                        screen.report([paths[:2], paths[2:]])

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
