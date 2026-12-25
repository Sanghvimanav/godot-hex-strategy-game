import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
T06 = ROOT / "docs/ai/t06"


def dashboard(*roots):
    return subprocess.check_output(
        [sys.executable, ROOT / "hex-strategy-game/tools/arena_dashboard.py", *roots], text=True)


class ArenaDashboardTest(unittest.TestCase):
    def test_empty_catalog_does_not_imply_zero_spend(self):
        with tempfile.TemporaryDirectory() as directory:
            html = dashboard(directory)
            self.assertIn("No public comparisons", html)
            self.assertIn("Unknown", html)
            self.assertNotIn("$25.00", html)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_archive_reports_comparison_once_without_guessing_missing_replays(self):
        html = dashboard(T06, T06)
        for item in ("balanced", "fast", "0 W · 1 D · 1 L", "23.05 ms", "45.004 ms",
                     "Replay unavailable", "2026-12", "$0.00", "Validation subtotal", "Unknown remaining"):
            self.assertIn(item, html)
        self.assertEqual(html.count("exp-t06-handwritten"), 1)

    def test_sealed_or_unregistered_records_never_expose_identifiers_or_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "records").mkdir()
            record = json.loads(next((T06 / "records").glob("*.json")).read_text())
            record["experiment_id"] = "exp-secret"
            path = root / "records/exp-secret.json"
            for purpose, source in (("confirmation", "compact-v4-619997"), ("selection", "private")):
                record["promotion_gate"]["snapshot"]["purpose"] = purpose
                record["data_sources"][0]["source_id"] = source
                record["frozen_conditions"]["fixture_or_seed_source"] = source
                path.write_text(json.dumps(record))
                html = dashboard(root)
                for private in ("secret", "fast", "23.05", "619997"):
                    self.assertNotIn(private, html)
                self.assertIn("No public comparisons", html)

    def test_unknown_usage_does_not_credit_the_full_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "records").mkdir()
            path = next((T06 / "records").glob("*.json"))
            record = json.loads(path.read_text())
            metrics = record["measurements"][0]["raw_metrics"]
            metrics["incremental_usd"] = 4.5
            (root / "records" / path.name).write_text(json.dumps(record))
            html = dashboard(root)
            self.assertIn("$4.50", html)
            self.assertIn("Unknown remaining", html)
            self.assertNotIn("$20.50", html)
            del metrics["incremental_usd"]
            (root / "records" / path.name).write_text(json.dumps(record))
            self.assertIn("Unknown used", dashboard(root))

    def test_lost_scenario_and_faction_survive_missing_trace(self):
        html = dashboard(T06)
        for item in ("baneling_flank", "zerg", "command_hex_capture", "Loss"):
            self.assertIn(item, html)

    def test_record_copy_cannot_double_charge_month(self):
        with tempfile.TemporaryDirectory() as directory:
            copy = shutil.copytree(T06, Path(directory) / "copy")
            self.assertEqual(dashboard(T06, copy).count("exp-t06-handwritten"), 1)

    def test_missing_timing_is_explicit_and_text_escaped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "records").mkdir()
            path = next((T06 / "records").glob("*.json"))
            record = json.loads(path.read_text())
            challenger = record["measurements"][0]["raw_metrics"]["challenger"]
            challenger["identifier"] = "<script>bad()</script>"
            del challenger["p95_ms"]
            (root / "records" / path.name).write_text(json.dumps(record))
            html = dashboard(root)
            self.assertIn("Unknown", html)
            self.assertNotIn("<script>", html)
            self.assertIn("balanced", html)

    def test_failed_game_is_separate_from_losses(self):
        with tempfile.TemporaryDirectory() as directory:
            root = shutil.copytree(T06, Path(directory) / "catalog")
            path = next((root / "records").glob("*.json"))
            record = json.loads(path.read_text())
            record["measurements"][0]["raw_metrics"]["counts"].update(champion=0, failed=1)
            path.write_text(json.dumps(record))
            manifest = next(root.glob("*/manifest.json"))
            games = json.loads(manifest.read_text())
            games["games"][1].update(valid=False, winner_agent="", termination_reason="invalid_order")
            manifest.write_text(json.dumps(games))
            html = dashboard(root)
            self.assertIn("1 failed", html)
            self.assertIn("invalid_order", html)
            self.assertIn("0 L", html)
