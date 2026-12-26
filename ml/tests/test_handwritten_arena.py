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

    def test_archived_records_match_compact_evidence(self):
        import hashlib
        for task, arms in (("t06", 1), ("t09", 4), ("t11", 9), ("t20", 8)):
            root = ROOT / "docs/ai" / task
            files = list((root / "records").glob("*.json"))
            self.assertEqual(len(files), arms)
            for path in files:
                with self.subTest(experiment=path.stem):
                    record = records.validate_record(json.loads(path.read_text()))
                    manifest = json.loads((root / "evidence" / path.name).read_text())
                    self.assertEqual(record["experiment_id"], manifest["experiment_id"])
                    self.assertEqual(record["promotion_gate"]["state"], "diagnostic_only")
                    self.assertEqual(record["frozen_conditions"], manifest["frozen_provenance"])
                    self.assertEqual(record["measurements"][0]["raw_metrics"], manifest["normalized_metrics"])
                    hashes = manifest["digests_sha256"]
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), hashes["records/" + path.name])
                    self.assertIn(path.stem + "/traces.jsonl", hashes)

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

    def test_screening_rejects_unsupported_search_flags(self):
        for flags in ({"paired_forecast": True}, ["selective_depth"]):
            challenger = {**self.plan["challenger"], "flags": flags}
            with self.subTest(flags=flags), self.assertRaisesRegex(ValueError, "unsupported search flags"):
                arena.freeze({**self.plan, "challenger": challenger}, self.revision)

    def test_screening_policy_and_seed_reservations(self):
        script = {"name": "pred", "specialist": "predictive"}
        plan = {**self.plan, "champion": script, "game_cap": 16, "seeds": list(range(630000, 630008))}
        record = arena.freeze(plan, self.revision)
        records.validate_record(record)
        self.assertIn("predictive", record["frozen_conditions"]["handwritten_evaluator"]["configuration"])
        for change in ({"seeds": [630001]}, {"champion": dict(script, specialist="typo")}):
            with self.assertRaises(ValueError):
                arena.freeze({**plan, **change}, self.revision)
