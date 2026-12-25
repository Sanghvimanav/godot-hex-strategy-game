import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
import experiment_records as records
import handwritten_arena
import full_game_gate as gate


class ReviewTests(unittest.TestCase):
    def test_old_pass_is_preserved_but_diagnostic_for_new_reviews(self):
        old = json.loads((ROOT / "docs/ai/t06/records/exp-t06-handwritten.json").read_text())
        stamp = old["promotion_gate"]
        stamp.update(gate_version="phase-1-v1", state="eligible_pass")
        checks = [{"check_id": "micro", "passed": True, "detail": "Legacy check"}]
        stamp["eligibility_assessment"] = dict(eligible=True, checks=checks,
                                               outcome_checks=checks, blocking_reasons=[])
        before = json.dumps(old)
        records.validate_record(old)
        self.assertEqual(gate.review(old, {}, [], {})["verdict"], "diagnostic_only")
        self.assertEqual(records.catalog_entry(old)["gate_version"], "phase-1-v1")
        self.assertIn("diagnostic only", records.render_view(old))
        self.assertEqual(json.dumps(old), before)

    def test_review_requires_approval_and_exact_frozen_sample(self):
        record, registry, games, checks = sample()
        for version in [None, "phase-1-v1"]:
            result = gate.review(record, registry, games, checks, approved_version=version)
            self.assertEqual(result["verdict"], "blocked")
            self.assertIn("owner", str(result["reasons"]))
        for rows in [games[:-1], []]:
            result = gate.review(record, registry, rows, checks, approved_version=gate.VERSION)
            self.assertEqual(result["verdict"], "inconclusive")
        self.assertEqual(assess(record, registry, games, checks)["verdict"], "pass")


def assess(*args):
    return gate.review(*args, approved_version=gate.VERSION)


def sample(outcomes=("win", "win"), openings=4):
    plan = json.loads((ROOT / "docs/ai/t06-plan.json").read_text())
    record = handwritten_arena.freeze(plan, "a" * 40)
    seeds = list(range(900000, 900000 + openings))
    plan.update(seeds=seeds, repeats=len(outcomes) // 2, game_cap=len(outcomes) * openings)
    record["promotion_gate"].update(gate_version=gate.VERSION, snapshot=dict(gate.SNAPSHOT))
    record["frozen_conditions"].update(fixture_or_seed_source="synthetic")
    record["data_sources"] = [{"source_id": "synthetic", "role": "unfamiliar_evaluation"}]
    registry = {"datasets": [{"source_id": "synthetic", "pool": "sealed", "seeds": seeds}]}
    digest = gate.conditions_digest(record)
    games = [dict(seed=seed, repeat=i // 2, faction=("terran", "zerg")[i % 2],
                  conditions_sha256=digest, outcome=result, max_decision_ms=125)
             for seed in seeds for i, result in enumerate(outcomes)]
    checks = dict(unfamiliar_improvement=True, no_critical_failures=True,
                  no_major_league_weakness=True, fair_information=True, legal_play=True,
                  family_deltas={"rush": 0.0}, material_faction_regressions={"terran": False, "zerg": False})
    return record, registry, games, checks


class EvidenceTests(unittest.TestCase):
    def test_contamination_drift_and_missing_provenance_block_review(self):
        record, registry, games, checks = sample()
        for bad in [{**registry, "retired": ["synthetic"]},
                    {"datasets": registry["datasets"] + [
                        {"source_id": "training", "pool": "development", "training": True,
                         "seeds": [900000]}]}, {"datasets": []}]:
            self.assertEqual(assess(record, bad, games, checks)["verdict"], "blocked")
        for change in ({"repeat": True}, {"seed": 1701}, {"faction": "zerg"},
                       {"outcome": "failure"}, {"max_decision_ms": float("nan")}):
            rows = [{**games[0], **change}, *games[1:]]
            self.assertEqual(assess(record, registry, rows, checks)["verdict"], "blocked")
        for change in ({"rules_version": "changed"}, {"plan": {}}, {"execution": None}):
            frozen = {**record["frozen_conditions"], **change}
            result = assess({**record, "frozen_conditions": frozen}, registry, games, checks)
            self.assertEqual(result["verdict"], "blocked")
            self.assertTrue(result["reasons"])
        record["promotion_gate"]["snapshot"]["min_score"] = 0
        self.assertEqual(assess(record, registry, games, checks)["verdict"], "blocked")
        self.assertEqual(assess({}, {}, [], {})["verdict"], "blocked")

    def test_exact_score_and_resolution_with_repeats_kept_together(self):
        outcomes = ["win"] * 5 + ["draw"] + ["loss"] * 4
        record, registry, games, checks = sample(outcomes * 2 + ["turn_cap"] * 4 + ["unresolved"] * 2)
        # 20/26 is below the threshold.
        result = assess(record, registry, games, checks)
        self.assertEqual(result["verdict"], "inconclusive")
        self.assertIn("resolution", str(result["reasons"]))
        record, registry, games, checks = sample(outcomes * 4 + ["turn_cap"] * 8 + ["unresolved"] * 2)
        result = assess(record, registry, games, checks)
        self.assertEqual(result["verdict"], "pass")
        metrics = result["metrics"]
        self.assertEqual(metrics["resolution"], .8)
        self.assertEqual(metrics["score"], .55)
        self.assertEqual(metrics["interval_95"], [.55, .55])
        self.assertEqual(metrics["turn_caps"], 32)
        self.assertEqual(metrics["score_unresolved_as_losses"], .44)
        games[0]["outcome"] = "draw"
        self.assertEqual(assess(record, registry, games, checks)["verdict"], "fail")

    def test_exact_lower_endpoint_is_inconclusive(self):
        record, registry, games, checks = sample()
        games[0]["outcome"] = games[2]["outcome"] = "loss"
        result = assess(record, registry, games, checks)
        self.assertEqual(result["metrics"]["interval_95"], [.5, 1])
        self.assertEqual(result["verdict"], "inconclusive")
        self.assertIn("confidence", str(result["reasons"]))

    def test_safeguards_are_mandatory_and_regressions_require_investigation(self):
        record, registry, games, checks = sample()
        for name in checks:
            missing = checks.copy()
            del missing[name]
            self.assertEqual(assess(record, registry, games, missing)["verdict"], "blocked")
            if type(checks[name]) is bool:
                result = assess(record, registry, games, {**checks, name: False})
                self.assertEqual(result["verdict"], "fail")
                self.assertIn(name, str(result["reasons"]))
        checks["family_deltas"] = {"rush": -.05, "retreat": -.051}
        checks["material_faction_regressions"]["zerg"] = True
        games[0]["max_decision_ms"] = 5000
        result = assess(record, registry, games, checks)
        self.assertEqual(result["investigations"], ["family:retreat", "faction:zerg"])
        self.assertEqual(result["verdict"], "pass")
        games[0]["max_decision_ms"] += 1
        self.assertEqual(assess(record, registry, games, checks)["verdict"], "fail")

    def test_micro_compiler_cannot_adopt_full_game_version_or_relabel_a_plan(self):
        from tempfile import TemporaryDirectory
        record, *_ = sample()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            records.start_experiment(root, record)
            with self.assertRaisesRegex(records.ValidationError, "phase-1-v1"):
                records.compile_merged_arena(root, record["experiment_id"], {}, "", "", "", 0, 0, 0, "")
            record["promotion_gate"]["gate_version"] = "phase-1-v1"
            with self.assertRaisesRegex(records.ValidationError, "gate_version"):
                records.write_record(root, record)

    def test_preflight_rejects_repeated_trace_identity_in_one_pool(self):
        record, registry, *_ = sample()
        registry["datasets"][0]["trace_sha256"] = ["a" * 64, "A" * 64]
        with self.assertRaisesRegex(ValueError, "trace"):
            gate.preflight(record, registry, approved_version=gate.VERSION)
