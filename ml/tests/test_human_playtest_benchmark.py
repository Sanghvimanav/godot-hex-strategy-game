import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

RUN = Path(__file__).resolve().parents[2] / "hex-strategy-game/tools/run_human_playtest_benchmark.sh"


class HumanPlaytestBenchmarkTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("ARENA_PLAYTESTS"), "requires seven private Arena recordings")
    def test_original_balanced_replays_both_sides_without_the_tutorial(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "replay"
            subprocess.run([RUN, out, os.environ["ARENA_PLAYTESTS"]], check=True)
            summary = json.loads((out / "manifest.json").read_text())
            self.assertEqual(7, summary["games"])
            self.assertEqual(5, summary["tutorial_turns"])
            self.assertFalse(summary["training_allowed"])
            self.assertFalse(summary["confirmation_allowed"])
            rows = [json.loads(line) for line in (out / "decisions.jsonl").read_text().splitlines()]
            expected = {(1701, "zerg"): 4, (1701, "terran"): 6,
                        (17539, "zerg"): 4, (17539, "terran"): 7,
                        (9620, "zerg"): 8, (9620, "terran"): 6}
            self.assertCountEqual(
                [(seed, side, turn) for (seed, side), n in expected.items() for turn in range(1, n + 1)],
                [(r["seed"], r["ai_group"], r["turn"]) for r in rows],
            )
            for row in rows:
                self.assertTrue(row["actions_match"], row)
                self.assertAlmostEqual(row["recorded_worst"], row["replayed_worst"], delta=1e-8)
