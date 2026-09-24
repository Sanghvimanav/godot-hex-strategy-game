"""Contract tests for the historical neural-versus-Handwritten Arena Backfill."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BACKFILL_TOOL = REPOSITORY_ROOT / "hex-strategy-game" / "tools" / "backfill_neural_arena_history.py"


class HistoricalArenaBackfillTests(unittest.TestCase):
    def test_backfill_creates_one_chronological_diagnostic_record_without_raw_traces(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "experiment-records"
            completed = subprocess.run(
                [sys.executable, str(BACKFILL_TOOL), "--root", str(root)],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            record = json.loads((root / "records" / "exp-historical-neural-arena-2026-09.json").read_text())
            catalog = json.loads((root / "catalog.json").read_text())
            view = (root / "views" / "exp-historical-neural-arena-2026-09.md").read_text()

        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["promotion_gate"]["state"], "diagnostic_only")
        self.assertEqual(
            [measurement["measurement_id"] for measurement in record["measurements"]],
            ["arena-fast-2x2-2026-09-06", "arena-fast-4x4-2026-09-07"],
        )
        self.assertEqual(
            record["measurements"][0]["raw_metrics"]["availability"]["outcome_accounting"],
            "not_recorded",
        )
        four_by_four = record["measurements"][1]["raw_metrics"]
        self.assertEqual(
            four_by_four["game_accounting"],
            {
                "challenger_wins": 0,
                "handwritten_wins": 12,
                "resolved_games": 12,
                "terminal_draws": 0,
                "unresolved_games": 4,
            },
        )
        self.assertEqual(
            {claim["evidence_quality"] for measurement in record["measurements"] for claim in measurement["raw_metrics"]["claims"]},
            {"code_history_inference", "recorded_summary"},
        )
        self.assertIn("not a Micro Arena fixture", record["promotion_gate"]["eligibility_assessment"]["blocking_reasons"][0])
        self.assertIn("Limitations:", catalog["records"][0]["hypothesis"])
        self.assertIn("limitation", catalog["records"][0]["strongest_result"].lower())
        self.assertIn("next decision", catalog["records"][0]["next_decision"].lower())
        self.assertNotIn("traces.jsonl", json.dumps(record))
        self.assertNotIn("traces.jsonl", view)

    def test_backfill_rejects_source_payloads_that_embed_raw_trace_data(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "invalid-backfill.json"
            source.write_text(
                json.dumps(
                    {
                        "historical_backfill_schema_version": 1,
                        "record": {"measurements": [{"raw_metrics": {"history": [{"turn": 1}]}}]},
                    }
                )
            )
            completed = subprocess.run(
                [sys.executable, str(BACKFILL_TOOL), "--root", str(Path(directory) / "records"), "--source", str(source)],
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("raw trace", completed.stderr.lower())


if __name__ == "__main__":
    unittest.main()
