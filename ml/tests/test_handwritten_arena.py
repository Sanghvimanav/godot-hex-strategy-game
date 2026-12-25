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

    def test_completed_pair_is_diagnostic_and_has_replay_evidence(self):
        record = arena.freeze(self.plan, self.revision)
        roles = ("champion", "challenger")
        games = []
        traces = []
        for side, other in (("terran", "zerg"), ("zerg", "terran")):
            games.append(dict(game_id=side, scenario_seed=619997, challenger_group=side,
                              champion_group=other, turns_played=1, valid=True, winner_agent="draw"))
            turn = {f"{side}_search_elapsed_ms": 2, f"{other}_search_elapsed_ms": 4,
                    f"{side}_search_simulations": 3, f"{other}_search_simulations": 12}
            traces.append(dict(game_id=side, history=[turn], decision_times_ms=[{side: 2, other: 4}]))
        manifest = dict(games=games, code_revision=self.revision, rules_version=self.revision,
                        counts={"draw": 2}, arena_suite_version=4, map_profile="compact_v1")
        for role in roles:
            profile = self.plan[role]
            manifest[role + "_profile"] = profile["name"]
            manifest[role + "_settings"] = dict(evaluator="handwritten", own_max_plans=profile["own"],
                                                opponent_max_plans=profile["replies"])
        with self.assertRaises(ValueError):
            arena.complete(record, manifest, traces[:1])
        result = arena.complete(record, manifest, traces)
        records.validate_record(result)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["promotion_gate"]["state"], "diagnostic_only")
        metrics = result["measurements"][0]["raw_metrics"]
        self.assertEqual(metrics["challenger"]["simulations"], 6)
        self.assertEqual(metrics["champion"]["p95_ms"], 4)
        self.assertEqual(metrics["incremental_usd"], 0)
        self.assertTrue(any(item["reference"].endswith("traces.jsonl") for item in result["raw_evidence"]))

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
        expected = record["measurements"][0]["raw_metrics"]
        plan = arena.freeze(self.plan, manifest["code_revision"])
        self.assertEqual(arena.complete(plan, manifest, traces)["measurements"][0]["raw_metrics"], expected)
