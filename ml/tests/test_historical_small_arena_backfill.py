"""Contract tests for the bounded historical Small-Arena self-play Backfill."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BACKFILL_TOOL = REPOSITORY_ROOT / "hex-strategy-game" / "tools" / "backfill_small_arena_history.py"


class HistoricalSmallArenaBackfillTests(unittest.TestCase):
    def test_backfill_preserves_each_v5_learning_curve_as_a_diagnostic_record(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "experiment-records"
            completed = subprocess.run(
                [sys.executable, str(BACKFILL_TOOL), "--root", str(root)],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            initial_one_milli = json.loads(
                (root / "records" / "exp-historical-small-arena-v5-lr1e-3-initial-2026-09.json").read_text()
            )
            continuation_one_milli = json.loads(
                (root / "records" / "exp-historical-small-arena-v5-lr1e-3-continuation-2026-09.json").read_text()
            )
            three_milli = json.loads(
                (root / "records" / "exp-historical-small-arena-v5-lr3e-3-2026-09.json").read_text()
            )
            catalog = json.loads((root / "catalog.json").read_text())

        self.assertEqual(initial_one_milli["status"], "completed")
        self.assertEqual(initial_one_milli["evidence_quality"], "reproducible_raw_output")
        self.assertEqual(initial_one_milli["promotion_gate"]["state"], "diagnostic_only")
        self.assertEqual(len(initial_one_milli["measurements"]), 6)
        self.assertEqual(initial_one_milli["measurements"][0]["measurement_id"], "small-arena-v5-lr1e-3-g0")
        self.assertEqual(initial_one_milli["measurements"][-1]["measurement_id"], "small-arena-v5-lr1e-3-g5")
        self.assertEqual(
            continuation_one_milli["measurements"][2]["raw_metrics"]["game_accounting"],
            {
                "challenger_wins": 17,
                "handwritten_wins": 76,
                "terminal_draws": 0,
                "unresolved_games": 67,
                "resolved_games": 93,
            },
        )
        self.assertEqual(len(three_milli["measurements"]), 6)
        self.assertEqual(three_milli["measurements"][2]["raw_metrics"]["decisive_challenger_win_rate"], 0.172)
        self.assertEqual(continuation_one_milli["frozen_conditions"]["code_revision"], "git:42d481a4de4a756674c87a605534b7c57f5697e3")
        self.assertEqual(
            {entry["experiment_id"] for entry in catalog["records"]},
            {
                "exp-historical-small-arena-v5-lr1e-3-initial-2026-09",
                "exp-historical-small-arena-v5-lr1e-3-continuation-2026-09",
                "exp-historical-small-arena-v5-lr3e-3-2026-09",
            },
        )
        self.assertIn("artifact digests", continuation_one_milli["strongest_result"].lower())
        self.assertNotIn("raw_trace", json.dumps([initial_one_milli, continuation_one_milli, three_milli]))

    def test_backfill_leaves_existing_combined_history_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = root / "records"
            records.mkdir()
            legacy = records / "exp-historical-small-arena-v5-lr1e-3-2026-09.json"
            source = BACKFILL_TOOL.with_name("historical_small_arena_backfill.json")
            record = json.loads(source.read_text())["records"][0]
            record["experiment_id"] = legacy.stem
            original = json.dumps(record)
            legacy.write_text(original)
            result = subprocess.run(
                [sys.executable, str(BACKFILL_TOOL), "--root", str(root)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("combined", result.stderr)
            self.assertEqual(list(records.iterdir()), [legacy])
            self.assertEqual(legacy.read_text(), original)
            self.assertFalse((root / "catalog.json").exists())

    def test_backfill_rejects_raw_trace_payloads_and_duplicate_experiment_ids(self) -> None:
        for records, expected_error in (
            ([{"experiment_id": "exp-a", "raw_trace": []}], "raw trace"),
            ([{"experiment_id": "exp-a"}, {"experiment_id": "exp-a"}], "duplicate experiment_id"),
        ):
            with self.subTest(expected_error=expected_error), tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "invalid-backfill.json"
                source.write_text(
                    json.dumps({"historical_backfill_schema_version": 1, "records": records})
                )
                completed = subprocess.run(
                    [sys.executable, str(BACKFILL_TOOL), "--root", str(Path(directory) / "records"), "--source", str(source)],
                    check=False,
                    capture_output=True,
                    text=True,
                )

            self.assertNotEqual(completed.returncode, 0)
            self.assertIn(expected_error, completed.stderr.lower())


if __name__ == "__main__":
    unittest.main()
