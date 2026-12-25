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
                self.assertEqual(4, len(set(row["distinct"]["indices"])))
                self.assertLessEqual(len(set(row["distinct"]["indices"]) - set(row["retained4"])), 1)
                self.assertIn(row["distinct"]["pick"], range(len(row["plans"])))
                self.assertTrue(row["actions_match"], row)
                self.assertAlmostEqual(row["recorded_worst"], row["replayed_worst"], delta=1e-8)

            # Complete even the rows that live search stopped evaluating early.
            for row in rows:
                lone_plan = row["seed"] == 9620 and row["ai_group"] == "terran" and row["turn"] >= 4
                self.assertEqual(1 if lone_plan else 4, len(row["plans"]))
                for plan in row["plans"]:
                    self.assertEqual(16, len(plan["source_scores"]))
                self.assertAlmostEqual(row["replayed_worst"], row["plans"][0]["worst4"], delta=1e-8)
            self.assertTrue(any(r["simulations"] < 16 for r in rows))

            eliminated = {(r["seed"], r["ai_group"], r["turn"]): r for r in rows if r["eliminated"]}
            self.assertEqual({
                (1701, "zerg", 4), (17539, "zerg", 4), (9620, "zerg", 8),
                (17539, "terran", 7), (9620, "terran", 6),
            }, set(eliminated))
            self.assertEqual({(1701, "zerg", 4), (17539, "zerg", 4)},
                             {key for key, r in eliminated.items() if not r["live8"]["eliminated"]})
            self.assertEqual(4, sum(r["live8"]["changed"] for r in rows))

            # A wider live search can change the proposals too. Isolate retention.
            self.assertEqual(3, sum(r["fixed8"] != 0 for r in rows))
            for seed, coverage, survivors in [
                (1701, "missing_reply", 3), (17539, "discarded_reply", 1),
                (9620, "discarded_reply", 0),
            ]:
                row = eliminated[seed, "zerg", 8 if seed == 9620 else 4]
                self.assertEqual(coverage, row["plans"][0]["coverage"])
                self.assertEqual(survivors, row["surviving_options"])
                self.assertEqual(row["fixed8"], row["live8"]["plan_index"])
            for (seed, side, turn), row in eliminated.items():
                if side == "terran":
                    self.assertEqual("covered", row["plans"][0]["coverage"])
                    self.assertEqual("missing_own_option", row["attribution"])

            flank = eliminated[1701, "zerg", 4]
            self.assertEqual(4, flank["source_safe_options"])
            self.assertGreater(flank["plans"][0]["worst4"], flank["plans"][1]["worst4"])
            self.assertLess(flank["plans"][0]["worst8"], flank["plans"][1]["worst8"])
            self.assertEqual(0, eliminated[17539, "zerg", 4]["source_safe_options"])
            self.assertEqual(1, eliminated[9620, "zerg", 8]["source_safe_options"])
            kite = next(r for r in rows if (r["seed"], r["ai_group"], r["turn"]) == (17539, "terran", 3))
            self.assertEqual("unresolved_ranking_regret", kite["attribution"])
            self.assertGreater(kite["regret"], 80)
