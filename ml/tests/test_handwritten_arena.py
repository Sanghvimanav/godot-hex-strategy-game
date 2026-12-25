import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
import handwritten_arena as arena
import experiment_records as records


class HandwrittenArenaTest(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((ROOT / "docs/ai/t06-plan.json").read_text())
        self.revision = "a" * 40

    def test_named_handwritten_comparison_freezes_conditions(self):
        record = arena.freeze(self.plan, self.revision)
        records.validate_record(record)
        frozen = record["frozen_conditions"]
        self.assertEqual(frozen["handwritten_evaluator"]["identifier"], "balanced")
        self.assertEqual(frozen["challenger"]["identifier"], "fast")
        self.assertEqual(frozen["challenger"]["model_or_checkpoint"], "not_applicable")
        self.assertEqual(frozen["plan"]["game_cap"], 2)

    def test_refuses_missing_lineage_exhaustion_and_unavailable_cost(self):
        for change in ({"game_cap": 1}, {"seconds_cap": 0}, {"incremental_usd": None},
                       {"incremental_usd": 1}, {"seeds": [1701]}, {"seeds": []},
                       {"champion": self.plan["challenger"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                arena.freeze({**self.plan, **change}, self.revision)
        with self.assertRaises(ValueError):
            arena.freeze(self.plan, "")

    def test_archived_pair_reconciles_settings_and_replays(self):
        folder = ROOT / "docs/ai/t06"
        experiment = self.plan["experiment_id"]
        record = records.validate_record(json.loads((folder / "records" / (experiment + ".json")).read_text()))
        manifest = json.loads((folder / experiment / "manifest.json").read_text())
        traces = [json.loads(line) for line in (folder / experiment / "traces.jsonl").read_text().splitlines()]
        for trace in traces:
            for turn in trace["history"]:
                for side in ("terran", "zerg"):
                    self.assertIsInstance(turn[side + "_actions"], list)
        plan = arena.freeze(self.plan, manifest["code_revision"])
        with self.assertRaises(ValueError):
            arena.complete(plan, manifest, traces[:1])
        with self.assertRaises(ValueError):
            arena.complete(plan, {**manifest, "counts": {"draw": 2}}, traces)
        with self.assertRaises(ValueError):
            arena.complete(plan, {**manifest, "champion_search_simulations": 0}, traces)
        self.assertEqual(record["promotion_gate"]["state"], "diagnostic_only")
        expected = record["measurements"][0]["raw_metrics"]
        self.assertEqual(arena.complete(plan, manifest, traces)["measurements"][0]["raw_metrics"], expected)

    def test_demo_seed_is_reserved_against_reuse(self):
        with self.assertRaises(ValueError):
            arena.freeze({**self.plan, "seeds": [619997, 620100], "game_cap": 4}, self.revision)

    def test_run_rejects_untracked_unit_definition_before_starting(self):
        import subprocess
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                            "commit", "--allow-empty", "-qm", "fixture"], cwd=root, check=True)
            units = root / "src/unit/definitions"
            units.mkdir(parents=True)
            (units / "extra.tres").touch()
            with patch.object(arena, "PROJECT", root), self.assertRaisesRegex(ValueError, "untracked"):
                arena.run(self.plan, root / "results", "unused")
            self.assertFalse((root / "results").exists())
