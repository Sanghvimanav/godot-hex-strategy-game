import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "hex-strategy-game" / "tools" / "experiment_records.py"
MERGE_TOOL = REPO_ROOT / "hex-strategy-game" / "tools" / "merge_ai_arena.py"


def planned_record() -> dict:
    return {
        "record_schema_version": 1,
        "experiment_id": "exp-neural-batch-leaves-2026-09",
        "created_at": "2026-09-23T12:00:00Z",
        "status": "planned",
        "hypothesis": "Batching neural leaf evaluation will improve useful search coverage.",
        "controlled_change": "Evaluate opponent-response leaves in batches.",
        "frozen_conditions": {
            "code_revision": "git:0123456789abcdef",
            "rules_version": "rules-v1",
            "fixture_or_seed_source": "frozen-fast-arena-v1",
            "challenger": {
                "kind": "neural_evaluator",
                "identifier": "neural-leaf-v1",
                "model_or_checkpoint": "planned",
                "configuration": "batch-opponent-leaves",
            },
            "handwritten_evaluator": {
                "identifier": "handwritten-evaluator-v1",
                "configuration": "default",
            },
            "execution": {
                "runner_type": "github_actions",
                "hardware": "ubuntu-cpu",
                "worker_count": 4,
                "decision_time_budget_ms": 30000,
            },
        },
        "data_sources": [],
        "raw_evidence": [],
        "pipeline": {
            "started_at": "2026-09-23T12:00:00Z",
            "candidate_pipeline_elapsed_seconds": None,
            "final_evaluation_elapsed_seconds": None,
            "total_experiment_elapsed_seconds": None,
            "cycles": [],
        },
        "authorship": {
            "hypothesis": "agent",
            "interpretation": "agent",
            "next_decision": "agent",
        },
        "interpretation": "Awaiting measured evidence.",
        "next_decision": "Run the frozen Arena after implementation.",
        "evidence_quality": "not_yet_measured",
        "promotion_gate": {
            "gate_version": "phase-1-v1",
            "state": "not_assessed",
            "snapshot": {"fixture": "micro-arena-v1"},
        },
        "measurements": [],
        "amendments": [],
    }


def arena_planned_record() -> dict:
    record = planned_record()
    record["experiment_id"] = "exp-neural-arena-2026-09"
    record["frozen_conditions"] = {
        "code_revision": "git:abcdef012345",
        "rules_version": "rules-v1",
        "fixture_or_seed_source": "arena-v7:fast:77",
        "challenger": {
            "kind": "neural",
            "identifier": "challenger-fast",
            "model_or_checkpoint": "artifact:42/value.pt",
            "configuration": '{"own_max_plans":2}',
        },
        "handwritten_evaluator": {
            "identifier": "champion-fast",
            "configuration": '{"own_max_plans":2}',
        },
        "execution": {
            "runner_type": "github_actions",
            "hardware": "ubuntu-cpu",
            "worker_count": 4,
            "decision_time_budget_ms": 30000,
        },
    }
    record["pipeline"]["training_source_ids"] = []
    return record


def promotion_gate_snapshot() -> dict:
    return {
        "fixture": "micro-arena-v1",
        "minimum_challenger_resolved_win_rate": 0.75,
        "minimum_resolution_rate": 0.5,
        "required_challenger_groups": ["terran", "zerg"],
        "require_equal_decision_time_budgets": True,
        "require_observed_decision_time_within_budget": True,
        "required_runner_type": "github_actions",
        "required_hardware": "ubuntu-cpu",
        "required_worker_count": 4,
        "required_unit_time_limit_ms": 30000,
        "maximum_pipeline_elapsed_seconds": 10800,
    }


def diagnostic_gate_assessment() -> dict:
    return {
        "eligible": False,
        "checks": [{"check_id": "legacy-diagnostic", "passed": False, "detail": "Legacy diagnostic record."}],
        "outcome_checks": [{"check_id": "legacy-outcome", "passed": False, "detail": "Legacy diagnostic result."}],
        "blocking_reasons": ["Legacy diagnostic record."],
    }


def merged_arena_artifact() -> dict:
    return {
        "manifest_schema_version": 1,
        "arena_suite_version": "arena-v7",
        "preset": "fast",
        "seed_base": 77,
        "code_revision": "git:abcdef012345",
        "rules_version": "rules-v1",
        "map_profile": "legacy-v1",
        "checkpoint_source": "artifact:42/value.pt",
        "champion_profile": "champion-fast",
        "challenger_profile": "challenger-fast",
        "champion_evaluator": "handwritten",
        "challenger_evaluator": "neural",
        "champion_settings": {"own_max_plans": 2},
        "challenger_settings": {"own_max_plans": 2},
        "generation_shards": 4,
        "games_played": 4,
        "pairs_played": 2,
        "counts": {"challenger": 1, "champion": 1, "draw": 1, "unresolved": 1},
        "pair_counts": {"challenger": 0, "champion": 1, "tie": 0, "unresolved": 1},
        "family_counts": {"crossfire": {"challenger": 1, "champion": 1, "draw": 1, "unresolved": 1}},
        "pair_family_counts": {"crossfire": {"challenger": 0, "champion": 1, "tie": 0, "unresolved": 1}},
        "challenger_faction_counts": {
            "terran": {"challenger": 1, "champion": 0, "draw": 1, "unresolved": 0},
            "zerg": {"challenger": 0, "champion": 1, "draw": 0, "unresolved": 1},
        },
        "winner_faction_counts": {"terran": 1, "zerg": 1, "draw": 1, "unresolved": 1},
        "termination_counts": {"elimination": 2, "draw": 1, "turn_limit": 1},
        "champion_search": {"decisions": 8, "mean_decision_ms": 12.5, "max_decision_ms": 20, "simulations": 32},
        "challenger_search": {"decisions": 8, "mean_decision_ms": 14.5, "max_decision_ms": 25, "simulations": 28},
        "execution_provenance": {
            "runner_type": "github_actions",
            "hardware": "ubuntu-cpu",
            "worker_count": 4,
            "champion_decision_time_budget_ms": 30000,
            "challenger_decision_time_budget_ms": 30000,
            "unit_time_limit_ms": 30000,
        },
        "games": [{"game_id": "raw-game", "raw_trace": "must-not-be-embedded"}],
    }


def promotion_eligible_arena_artifact() -> dict:
    artifact = merged_arena_artifact()
    artifact["counts"] = {"challenger": 3, "champion": 0, "draw": 1, "unresolved": 0}
    artifact["family_counts"] = {"crossfire": {"challenger": 3, "champion": 0, "draw": 1, "unresolved": 0}}
    artifact["challenger_faction_counts"] = {
        "terran": {"challenger": 2, "champion": 0, "draw": 0, "unresolved": 0},
        "zerg": {"challenger": 1, "champion": 0, "draw": 1, "unresolved": 0},
    }
    return artifact


def arena_shard_manifest() -> dict:
    return {
        "manifest_schema_version": 1,
        "arena_suite_version": "arena-v7",
        "preset": "fast",
        "seed_base": 77,
        "code_revision": "git:abcdef012345",
        "rules_version": "rules-v1",
        "map_profile": "legacy-v1",
        "champion_profile": "champion-fast",
        "challenger_profile": "challenger-fast",
        "champion_evaluator": "handwritten",
        "challenger_evaluator": "neural",
        "champion_settings": {"own_max_plans": 2},
        "challenger_settings": {"own_max_plans": 2},
        "preset_games": 2,
        "preset_pairs": 1,
        "shard_index": 0,
        "shard_count": 1,
        "games": [
            {
                "game_id": "game-1",
                "pair_id": "pair-1",
                "challenger_group": "terran",
                "winner_agent": "challenger",
                "winner_group": "terran",
                "termination_reason": "elimination",
                "base_scenario_id": "crossfire",
                "turns_played": 5,
                "max_non_progress_streak": 0,
                "champion_search": {"elapsed_ms": 10, "decisions": 1, "simulations": 2, "max_elapsed_ms": 10},
                "challenger_search": {"elapsed_ms": 12, "decisions": 1, "simulations": 3, "max_elapsed_ms": 12},
            },
            {
                "game_id": "game-2",
                "pair_id": "pair-1",
                "challenger_group": "zerg",
                "winner_agent": "challenger",
                "winner_group": "zerg",
                "termination_reason": "elimination",
                "base_scenario_id": "crossfire",
                "turns_played": 5,
                "max_non_progress_streak": 0,
                "champion_search": {"elapsed_ms": 11, "decisions": 1, "simulations": 2, "max_elapsed_ms": 11},
                "challenger_search": {"elapsed_ms": 13, "decisions": 1, "simulations": 3, "max_elapsed_ms": 13},
            },
        ],
    }


class ExperimentRecordCliTests(unittest.TestCase):
    def run_tool(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(TOOL), *args],
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
            check=check,
        )

    def write_input(self, directory: Path, name: str, payload: dict) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def check_pool(self, purpose, registry, source="fixture", training=None, role_train="self_play_training"):
        record = arena_planned_record()
        record["frozen_conditions"]["fixture_or_seed_source"] = source
        role = "familiar_evaluation" if purpose == "diagnosis" else "unfamiliar_evaluation"
        record["data_sources"] = [{"source_id": source, "role": role}]
        if training:
            record["pipeline"]["training_source_ids"] = [training]
            record["data_sources"].append({"source_id": training, "role": role_train})
        with tempfile.TemporaryDirectory() as tmp:
            plan = self.write_input(Path(tmp), "plan.json", record)
            datasets = self.write_input(Path(tmp), "datasets.json", registry)
            result = self.run_tool("check-pools", "--record", str(plan), "--registry", str(datasets),
                                   "--purpose", purpose, check=False)
            self.assertEqual(json.loads(plan.read_text()), record)
            return result

    def test_pool_enforces_evaluation_purpose(self):
        for pool, intended in [("development", "diagnosis"), ("validation", "selection"),
                               ("sealed", "confirmation"), ("human", "human_evaluation")]:
            registry = {"datasets": [{"source_id": "fixture", "pool": pool, "seeds": [555]}]}
            for purpose in ("diagnosis", "selection", "confirmation", "human_evaluation"):
                with self.subTest(pool=pool, purpose=purpose):
                    result = self.check_pool(purpose, registry)
                    self.assertEqual(result.returncode, 0 if purpose == intended else 1, result.stderr)

    def test_pool_rejects_training_overlap_by_seed_or_trace(self):
        fixture = {"source_id": "fixture", "pool": "validation", "seeds": [555], "trace_sha256": ["a" * 64]}
        training = {"source_id": "train", "pool": "development", "training": True, "seeds": [556]}
        registry = {"datasets": [fixture, training]}
        self.assertEqual(self.check_pool("selection", registry, training="train").returncode, 0)
        for change in [{"seeds": [555]}, {"trace_sha256": ["A" * 64]}, {"seeds": []},
                       {"seeds": ["555"]}, {"training": False}, {"pool": "human"}]:
            with self.subTest(change=change):
                registry["datasets"][1] = {**training, **change}
                self.assertEqual(self.check_pool("selection", registry, training="train").returncode, 1)

    def test_pool_reserves_procedural_training_openings(self):
        for family in range(1, 9):
            for variant in (1, 2):
                seed = 510000 + family * 100 + variant
                with self.subTest(seed=seed):
                    fixture = {"source_id": "fixture", "pool": "sealed", "seeds": [seed]}
                    result = self.check_pool("confirmation", {"datasets": [fixture]})
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("share an opening seed", result.stderr)

    def test_pool_retired_sealed_set_is_diagnostic_even_after_renaming(self):
        registry = {"datasets": [{"source_id": "fixture", "pool": "sealed", "seeds": [555]}]}
        self.assertEqual(self.check_pool("confirmation", registry).returncode, 0)
        registry["retired"] = ["fixture"]
        self.assertEqual(self.check_pool("confirmation", registry).returncode, 1)
        self.assertEqual(self.check_pool("diagnosis", registry).returncode, 0)
        registry["datasets"].append({"source_id": "replacement", "pool": "sealed", "seeds": [555]})
        self.assertEqual(self.check_pool("confirmation", registry, "replacement").returncode, 1)
        registry["datasets"][1]["seeds"] = [556]
        self.assertEqual(self.check_pool("confirmation", registry, "replacement").returncode, 0)

    def test_phase1_demonstration_families_cannot_be_evaluation_fixtures(self):
        source = "phase1-arena-demonstrations"
        registry = {"datasets": [{"source_id": "fixture", "pool": "validation", "seeds": [555]}]}
        options = dict(training=source, role_train="targeted_human_example")
        self.assertEqual(self.check_pool("selection", registry, **options).returncode, 0)
        self.assertEqual(self.check_pool("selection", registry, training=source).returncode, 1)
        for seed in (1701, 9620, 17539, 33377):
            registry["datasets"][0]["seeds"] = [seed]
            self.assertEqual(self.check_pool("selection", registry, **options).returncode, 1)
        for fixture in ("balanced-seven", "arena-v4-other-public-openings"):
            self.assertEqual(self.check_pool("diagnosis", {"datasets": []}, fixture, **options).returncode, 1)

    def test_pool_reserves_inspected_human_games_for_diagnosis(self):
        empty = {"datasets": []}
        source = "balanced-seven"
        self.assertEqual(self.check_pool("diagnosis", empty, source).returncode, 0)
        self.assertEqual(self.check_pool("human_evaluation", empty, source).returncode, 1)
        known = json.loads((TOOL.parent / "known_datasets.json").read_text())["datasets"]
        historical = next(item for item in known if item["source_id"] == source)
        self.assertEqual(len(set(historical["trace_sha256"])), 7)
        for seed in [1701, 9620, 17539]:
            fixture = {"source_id": "fixture", "pool": "sealed", "seeds": [seed]}
            self.assertEqual(self.check_pool("confirmation", {"datasets": [fixture]}).returncode, 1)
        for digest in historical["trace_sha256"]:
            train = {"source_id": "train", "pool": "development", "training": True,
                     "seeds": [555], "trace_sha256": [digest]}
            result = self.check_pool("diagnosis", {"datasets": [train]}, source, training="train")
            self.assertEqual(result.returncode, 1)

    def test_pool_fails_closed_on_unrecognized_retirement_or_trace_fields(self):
        fixture = {"source_id": "fixture", "pool": "sealed", "seeds": [555]}
        for registry in [{"datasets": [fixture], "retire": ["fixture"]},
                         {"datasets": [{**fixture, "retired": True}]},
                         {"datasets": [{**fixture, "trace": "unknown"}]}]:
            self.assertEqual(self.check_pool("confirmation", registry).returncode, 1)

    def test_write_planned_record_creates_discoverable_catalog_and_view(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            source = self.write_input(Path(tmp), "planned.json", planned_record())

            self.run_tool("write", "--root", str(root), "--record", str(source))

            catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog["catalog_schema_version"], 1)
            self.assertEqual(len(catalog["records"]), 1)
            entry = catalog["records"][0]
            self.assertEqual(entry["experiment_id"], "exp-neural-batch-leaves-2026-09")
            self.assertEqual(entry["status"], "planned")
            self.assertEqual(entry["gate_state"], "not_assessed")
            self.assertEqual(entry["evidence_quality"], "not_yet_measured")
            self.assertIsNone(entry["strongest_result"])
            self.assertIn("Batching neural leaf evaluation", entry["hypothesis"])
            self.assertIn("Run the frozen Arena", entry["next_decision"])
            view = (root / "views" / "exp-neural-batch-leaves-2026-09.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("# Experiment exp-neural-batch-leaves-2026-09", view)
            self.assertIn("Awaiting measured evidence.", view)

    def test_compile_arena_turns_merged_artifact_into_aggregate_completed_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            record_source = self.write_input(Path(tmp), "planned.json", record)
            arena_source = self.write_input(Path(tmp), "merged-arena.json", merged_arena_artifact())
            self.run_tool("write", "--root", str(root), "--record", str(record_source))
            record["status"] = "in_progress"
            record["data_sources"] = [
                {"source_id": "self-play-v2", "role": "self_play_training"}
            ]
            record["raw_evidence"] = [
                {"reference": "artifact:98/self-play.json", "description": "Self-play training data"}
            ]
            record["pipeline"]["cycles"] = [
                {
                    "cycle_id": "cycle-training",
                    "started_at": "2026-09-23T12:30:00Z",
                    "ended_at": "2026-09-23T13:00:00Z",
                    "data_volume": {"examples": 100},
                    "elapsed_seconds": 3600,
                    "diagnostics": {"loss": 0.5},
                    "interim_result": "Training complete.",
                }
            ]
            record_source.write_text(json.dumps(record), encoding="utf-8")
            self.run_tool("write", "--root", str(root), "--record", str(record_source))

            self.run_tool(
                "compile-arena",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--arena",
                str(arena_source),
                "--recorded-at",
                "2026-09-23T15:00:00Z",
                "--arena-started-at",
                "2026-09-23T13:00:00Z",
                "--pipeline-ended-at",
                "2026-09-23T15:00:00Z",
                "--candidate-pipeline-elapsed-seconds",
                "3600",
                "--final-evaluation-elapsed-seconds",
                "7200",
                "--total-experiment-elapsed-seconds",
                "10800",
                "--raw-artifact-reference",
                "artifact:99/merged-arena.json",
            )

            stored = json.loads(
                (root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(stored["status"], "completed")
            self.assertEqual(stored["evidence_quality"], "reproducible_raw_output")
            self.assertEqual(stored["promotion_gate"]["state"], "diagnostic_only")
            metrics = stored["measurements"][0]["raw_metrics"]
            self.assertEqual(metrics["game_accounting"]["terminal_draws"], 1)
            self.assertEqual(metrics["game_accounting"]["resolved_games"], 3)
            self.assertEqual(metrics["matched_pair_accounting"]["handwritten_wins"], 1)
            self.assertEqual(metrics["matched_pair_results_by_family"]["crossfire"]["champion"], 1)
            self.assertEqual(metrics["per_group_outcomes"]["zerg"]["unresolved"], 1)
            self.assertEqual(metrics["search_observations"]["challenger"]["simulations"], 28)
            self.assertEqual([cycle["cycle_id"] for cycle in stored["pipeline"]["cycles"]], ["cycle-training", "arena-arena-v7:fast:77"])
            self.assertEqual([source["source_id"] for source in stored["data_sources"]], ["self-play-v2", "arena-v7:fast:77"])
            self.assertEqual([evidence["reference"] for evidence in stored["raw_evidence"]], ["artifact:98/self-play.json", "artifact:99/merged-arena.json"])
            self.assertEqual(stored["raw_evidence"][-1]["reference"], "artifact:99/merged-arena.json")
            self.assertNotIn("must-not-be-embedded", json.dumps(stored))
            self.assertIn("Experiment exp-neural-arena-2026-09", (root / "views" / f"{record['experiment_id']}.md").read_text())

    def test_fresh_experiment_automatically_accumulates_cycles_before_arena_completion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            plan_source = self.write_input(Path(tmp), "experiment-plan.json", record)
            self.run_tool("start", "--root", str(root), "--plan", str(plan_source))
            started = json.loads((root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(started["status"], "planned")
            self.assertEqual(started["hypothesis"], record["hypothesis"])
            self.assertEqual(started["frozen_conditions"]["challenger"], record["frozen_conditions"]["challenger"])
            self.assertEqual(started["promotion_gate"]["snapshot"], record["promotion_gate"]["snapshot"])

            cycle_inputs = [
                {
                    "cycle_id": "self-play-01",
                    "started_at": "2026-09-23T12:10:00Z",
                    "ended_at": "2026-09-23T12:20:00Z",
                    "data_sources": [{"source_id": "self-play-01", "role": "self_play_training"}],
                    "data_volume": {"positions": 200},
                    "elapsed_seconds": 600,
                    "diagnostics": {"unique_openings": 12},
                    "interim_result": "Collected self-play positions.",
                    "identity": {"code_revision": "git:abcdef012345", "model_or_checkpoint": "not_applicable"},
                    "raw_evidence": [{"reference": "artifact:1/self-play.jsonl", "description": "Self-play positions"}],
                },
                {
                    "cycle_id": "targeted-human-01",
                    "started_at": "2026-09-23T12:20:00Z",
                    "ended_at": "2026-09-23T12:30:00Z",
                    "data_sources": [{"source_id": "human-01", "role": "targeted_human_example"}],
                    "data_volume": {"positions": 20},
                    "elapsed_seconds": 600,
                    "diagnostics": {"reviewed_examples": 20},
                    "interim_result": "Captured targeted human examples.",
                    "identity": {"code_revision": "git:abcdef012345", "model_or_checkpoint": "not_applicable"},
                    "raw_evidence": [{"reference": "artifact:2/human.jsonl", "description": "Targeted human examples"}],
                },
                {
                    "cycle_id": "training-01",
                    "started_at": "2026-09-23T12:30:00Z",
                    "ended_at": "2026-09-23T13:00:00Z",
                    "source_ids": ["self-play-01", "human-01"],
                    "data_volume": {"examples": 220, "epochs": 3},
                    "elapsed_seconds": 1800,
                    "diagnostics": {"validation_loss": 0.25},
                    "interim_result": "Trained candidate checkpoint.",
                    "identity": {"code_revision": "git:abcdef012345", "model_or_checkpoint": "artifact:3/value.pt"},
                    "raw_evidence": [{"reference": "artifact:3/training.json", "description": "Training metrics"}],
                },
                {
                    "cycle_id": "interim-evaluation-01",
                    "started_at": "2026-09-23T13:00:00Z",
                    "ended_at": "2026-09-23T13:10:00Z",
                    "data_sources": [{"source_id": "interim-suite", "role": "familiar_evaluation"}],
                    "data_volume": {"games": 4},
                    "elapsed_seconds": 600,
                    "diagnostics": {"challenger_wins": 3},
                    "interim_result": "Candidate advanced to final Arena evaluation.",
                    "identity": {"code_revision": "git:abcdef012345", "model_or_checkpoint": "artifact:3/value.pt"},
                    "raw_evidence": [{"reference": "artifact:4/interim.json", "description": "Interim evaluation"}],
                },
            ]
            for index, cycle in enumerate(cycle_inputs):
                cycle_source = self.write_input(Path(tmp), f"cycle-{index}.json", cycle)
                result = self.run_tool(
                    "capture-cycle", "--root", str(root), "--experiment-id", record["experiment_id"], "--cycle", str(cycle_source), check=False
                )
                self.assertEqual(result.returncode, 0, result.stderr)

            arena_source = self.write_input(Path(tmp), "merged-arena.json", merged_arena_artifact())
            self.run_tool(
                "complete-arena",
                "--root", str(root),
                "--experiment-id", record["experiment_id"],
                "--arena", str(arena_source),
                "--recorded-at", "2026-09-23T13:30:00Z",
                "--arena-started-at", "2026-09-23T13:10:00Z",
                "--pipeline-ended-at", "2026-09-23T13:30:00Z",
                "--raw-artifact-reference", "artifact:5/merged-arena.json",
            )

            stored = json.loads((root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["status"], "completed")
            self.assertEqual(stored["pipeline"]["candidate_pipeline_elapsed_seconds"], 3600)
            self.assertEqual(stored["pipeline"]["final_evaluation_elapsed_seconds"], 1200)
            self.assertEqual(stored["pipeline"]["total_experiment_elapsed_seconds"], 5400)
            self.assertEqual(
                [cycle["cycle_id"] for cycle in stored["pipeline"]["cycles"]],
                ["self-play-01", "targeted-human-01", "training-01", "interim-evaluation-01", "arena-arena-v7:fast:77"],
            )
            self.assertEqual(stored["pipeline"]["training_source_ids"], ["self-play-01", "human-01"])
            self.assertEqual(stored["pipeline"]["cycles"][2]["identity"]["model_or_checkpoint"], "artifact:3/value.pt")
            self.assertEqual(stored["pipeline"]["cycles"][1]["raw_artifact_references"][0]["reference"], "artifact:2/human.jsonl")
            self.assertEqual(
                [source["role"] for source in stored["data_sources"]],
                ["self_play_training", "targeted_human_example", "familiar_evaluation", "familiar_evaluation"],
            )
            self.assertIn(stored["promotion_gate"]["state"], {"diagnostic_only", "eligible_pass", "eligible_fail"})
            catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))["records"][0]
            self.assertEqual(catalog["next_decision"], record["next_decision"])
            self.assertEqual(catalog["chronology"][0]["cycle_id"], "self-play-01")
            self.assertEqual(catalog["chronology"][-1]["cycle_id"], "arena-arena-v7:fast:77")
            view = (root / "views" / f"{record['experiment_id']}.md").read_text(encoding="utf-8")
            self.assertIn("## Pipeline chronology", view)
            self.assertIn("targeted-human-01", view)

    def test_fresh_experiment_can_be_invalidated_after_capturing_a_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            plan_source = self.write_input(Path(tmp), "experiment-plan.json", record)
            self.run_tool("start", "--root", str(root), "--plan", str(plan_source))
            cycle_source = self.write_input(
                Path(tmp),
                "self-play-cycle.json",
                {
                    "cycle_id": "self-play-01",
                    "started_at": "2026-09-23T12:10:00Z",
                    "ended_at": "2026-09-23T12:20:00Z",
                    "data_sources": [{"source_id": "self-play-01", "role": "self_play_training"}],
                    "data_volume": {"positions": 200},
                    "elapsed_seconds": 600,
                    "diagnostics": {"unique_openings": 12},
                    "interim_result": "Collected self-play positions.",
                    "identity": {"code_revision": "git:abcdef012345", "model_or_checkpoint": "not_applicable"},
                    "raw_evidence": [{"reference": "artifact:1/self-play.jsonl", "description": "Self-play positions"}],
                },
            )
            self.run_tool(
                "capture-cycle", "--root", str(root), "--experiment-id", record["experiment_id"], "--cycle", str(cycle_source)
            )
            self.run_tool(
                "invalidate", "--root", str(root), "--experiment-id", record["experiment_id"],
                "--reason", "The candidate checkpoint did not meet the interim diagnostic threshold.",
            )

            stored = json.loads((root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["status"], "invalidated")
            self.assertEqual(stored["pipeline"]["cycles"][0]["cycle_id"], "self-play-01")
            self.assertIn("did not meet", stored["invalidation_reason"])

    def test_compile_arena_separates_promotion_eligibility_from_its_raw_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            record["promotion_gate"]["snapshot"] = promotion_gate_snapshot()
            record_source = self.write_input(Path(tmp), "planned.json", record)
            arena_source = self.write_input(Path(tmp), "merged-arena.json", promotion_eligible_arena_artifact())
            self.run_tool("write", "--root", str(root), "--record", str(record_source))

            self.run_tool(
                "compile-arena", "--root", str(root), "--experiment-id", record["experiment_id"],
                "--arena", str(arena_source), "--recorded-at", "2026-09-23T15:00:00Z",
                "--arena-started-at", "2026-09-23T13:00:00Z",
                "--pipeline-ended-at", "2026-09-23T15:00:00Z",
                "--candidate-pipeline-elapsed-seconds", "3600",
                "--final-evaluation-elapsed-seconds", "7200",
                "--total-experiment-elapsed-seconds", "10800",
                "--raw-artifact-reference", "artifact:99/merged-arena.json",
            )

            stored = json.loads((root / "records/exp-neural-arena-2026-09.json").read_text())
            gate = stored["promotion_gate"]
            self.assertEqual(gate["snapshot"], promotion_gate_snapshot())
            self.assertEqual(gate["state"], "eligible_pass")
            self.assertTrue(gate["eligibility_assessment"]["eligible"])
            self.assertEqual(gate["eligibility_assessment"]["blocking_reasons"], [])
            self.assertEqual(stored["measurements"][0]["raw_metrics"]["game_accounting"]["terminal_draws"], 1)
            view = (root / "views/exp-neural-arena-2026-09.md").read_text()
            self.assertIn("## Promotion gate", view)
            self.assertIn("eligibility_assessment", view)

    def test_compile_arena_keeps_failed_integrity_results_diagnostic(self) -> None:
        cases = (
            ("unequal-budgets", lambda record, arena: arena["execution_provenance"].update({"challenger_decision_time_budget_ms": 25000}), "equal_decision_time_budgets", "10800"),
            ("over-observed-limit", lambda record, arena: arena["challenger_search"].update({"max_decision_ms": 30001}), "observed_decision_time_limits", "10800"),
            ("rules-mismatch", lambda record, arena: arena.update({"rules_version": "rules-v2"}), "matching_rules_version", "10800"),
            ("code-revision-mismatch", lambda record, arena: arena.update({"code_revision": "git:changed"}), "matching_code_revision", "10800"),
            ("missing-code-revision", lambda record, arena: arena.pop("code_revision"), "matching_code_revision", "10800"),
            ("missing-provenance", lambda record, arena: arena.pop("execution_provenance"), "execution_provenance", "10800"),
            ("missing-training-lineage", lambda record, arena: record["pipeline"].pop("training_source_ids"), "training_data_lineage", "10800"),
            ("pipeline-over-budget", lambda record, arena: None, "pipeline_time_limit", "10801"),
            ("incomplete-groups", lambda record, arena: arena["challenger_faction_counts"].pop("zerg"), "complete_group_coverage", "10800"),
            ("evaluation-leakage", lambda record, arena: (record.update({"data_sources": [{"source_id": "arena-v7:fast:77", "role": "familiar_evaluation"}]}), record["pipeline"].update({"training_source_ids": ["arena-v7:fast:77"]})), "training_data_lineage", "10800"),
            ("unfamiliar-evaluation-leakage", lambda record, arena: (record.update({"data_sources": [{"source_id": "held-out-v1", "role": "unfamiliar_evaluation"}]}), record["pipeline"].update({"training_source_ids": ["held-out-v1"]})), "training_data_lineage", "10800"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            for name, mutate, expected_check, total_elapsed in cases:
                with self.subTest(name=name):
                    root = Path(tmp) / name / "experiment-records"
                    record = arena_planned_record()
                    record["experiment_id"] = f"exp-neural-arena-{name}-2026-09"
                    record["promotion_gate"]["snapshot"] = promotion_gate_snapshot()
                    artifact = promotion_eligible_arena_artifact()
                    mutate(record, artifact)
                    record_source = self.write_input(Path(tmp) / name, "planned.json", record)
                    arena_source = self.write_input(Path(tmp) / name, "merged-arena.json", artifact)
                    self.run_tool("write", "--root", str(root), "--record", str(record_source))

                    self.run_tool(
                        "compile-arena", "--root", str(root), "--experiment-id", record["experiment_id"],
                        "--arena", str(arena_source), "--recorded-at", "2026-09-23T15:00:00Z",
                        "--arena-started-at", "2026-09-23T13:00:00Z",
                        "--pipeline-ended-at", "2026-09-23T15:00:00Z",
                        "--candidate-pipeline-elapsed-seconds", "3600",
                        "--final-evaluation-elapsed-seconds", "7200",
                        "--total-experiment-elapsed-seconds", total_elapsed,
                        "--raw-artifact-reference", f"artifact:99/{name}.json",
                    )

                    stored = json.loads((root / "records" / f"{record['experiment_id']}.json").read_text())
                    assessment = stored["promotion_gate"]["eligibility_assessment"]
                    self.assertEqual(stored["promotion_gate"]["state"], "diagnostic_only")
                    self.assertFalse(assessment["eligible"])
                    self.assertIn(expected_check, {check["check_id"] for check in assessment["checks"] if not check["passed"]})
                    self.assertEqual(
                        stored["measurements"][0]["raw_metrics"]["game_accounting"]["challenger_wins"],
                        artifact["counts"]["challenger"],
                    )

    def test_compile_arena_counts_draws_but_can_fail_a_qualified_gate_on_results(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            record["promotion_gate"]["snapshot"] = promotion_gate_snapshot()
            artifact = promotion_eligible_arena_artifact()
            artifact["counts"] = {"challenger": 2, "champion": 0, "draw": 1, "unresolved": 1}
            artifact["family_counts"] = {"crossfire": {"challenger": 2, "champion": 0, "draw": 1, "unresolved": 1}}
            artifact["challenger_faction_counts"] = {
                "terran": {"challenger": 2, "champion": 0, "draw": 0, "unresolved": 0},
                "zerg": {"challenger": 0, "champion": 0, "draw": 1, "unresolved": 1},
            }
            record_source = self.write_input(Path(tmp), "planned.json", record)
            arena_source = self.write_input(Path(tmp), "merged-arena.json", artifact)
            self.run_tool("write", "--root", str(root), "--record", str(record_source))

            self.run_tool(
                "compile-arena", "--root", str(root), "--experiment-id", record["experiment_id"],
                "--arena", str(arena_source), "--recorded-at", "2026-09-23T15:00:00Z",
                "--arena-started-at", "2026-09-23T13:00:00Z",
                "--pipeline-ended-at", "2026-09-23T15:00:00Z",
                "--candidate-pipeline-elapsed-seconds", "3600",
                "--final-evaluation-elapsed-seconds", "7200",
                "--total-experiment-elapsed-seconds", "10800",
                "--raw-artifact-reference", "artifact:99/merged-arena.json",
            )

            stored = json.loads((root / "records/exp-neural-arena-2026-09.json").read_text())
            assessment = stored["promotion_gate"]["eligibility_assessment"]
            self.assertEqual(stored["promotion_gate"]["state"], "eligible_fail")
            self.assertTrue(assessment["eligible"])
            self.assertEqual(stored["measurements"][0]["raw_metrics"]["game_accounting"]["terminal_draws"], 1)
            self.assertEqual(stored["measurements"][0]["raw_metrics"]["game_accounting"]["unresolved_games"], 1)

    def test_compile_arena_rejects_a_training_source_that_collides_with_its_evaluation_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            record["data_sources"] = [{"source_id": "arena-v7:fast:77", "role": "self_play_training"}]
            record["pipeline"]["training_source_ids"] = ["arena-v7:fast:77"]
            record_source = self.write_input(Path(tmp), "planned.json", record)
            arena_source = self.write_input(Path(tmp), "merged-arena.json", merged_arena_artifact())
            self.run_tool("start", "--root", str(root), "--plan", str(record_source))

            result = self.run_tool(
                "compile-arena", "--root", str(root), "--experiment-id", record["experiment_id"],
                "--arena", str(arena_source), "--recorded-at", "2026-09-23T15:00:00Z",
                "--arena-started-at", "2026-09-23T13:00:00Z", "--pipeline-ended-at", "2026-09-23T15:00:00Z",
                "--candidate-pipeline-elapsed-seconds", "3600", "--final-evaluation-elapsed-seconds", "7200",
                "--total-experiment-elapsed-seconds", "10800", "--raw-artifact-reference", "artifact:99/merged-arena.json",
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("cannot change role", result.stderr)

    def test_compile_arena_marks_absent_optional_metadata_without_copying_raw_games(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            record["experiment_id"] = "exp-neural-arena-metadata-2026-09"
            record["frozen_conditions"]["challenger"]["model_or_checkpoint"] = "not_recorded"
            artifact = merged_arena_artifact()
            del artifact["checkpoint_source"]
            del artifact["map_profile"]
            record_source = self.write_input(Path(tmp), "planned.json", record)
            arena_source = self.write_input(Path(tmp), "merged-arena.json", artifact)
            self.run_tool("write", "--root", str(root), "--record", str(record_source))

            self.run_tool(
                "compile-arena", "--root", str(root), "--experiment-id", record["experiment_id"],
                "--arena", str(arena_source), "--recorded-at", "2026-09-23T15:00:00Z",
                "--arena-started-at", "2026-09-23T13:00:00Z",
                "--pipeline-ended-at", "2026-09-23T15:00:00Z",
                "--candidate-pipeline-elapsed-seconds", "3600",
                "--final-evaluation-elapsed-seconds", "7200",
                "--total-experiment-elapsed-seconds", "10800",
                "--raw-artifact-reference", "artifact:100/merged-arena.json",
            )

            stored = json.loads(
                (root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8")
            )
            metadata = stored["measurements"][0]["raw_metrics"]["arena_metadata"]
            self.assertEqual(metadata["map_profile"], "not_recorded")
            self.assertEqual(stored["frozen_conditions"]["challenger"]["model_or_checkpoint"], "not_recorded")

    def test_compile_arena_writes_deterministic_normalized_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            artifact = merged_arena_artifact()
            reordered_artifact = {key: artifact[key] for key in reversed(artifact)}
            roots = []
            for index, arena in enumerate((artifact, reordered_artifact)):
                root = Path(tmp) / f"experiment-records-{index}"
                record_source = self.write_input(Path(tmp), f"planned-{index}.json", arena_planned_record())
                arena_source = self.write_input(Path(tmp), f"merged-arena-{index}.json", arena)
                self.run_tool("write", "--root", str(root), "--record", str(record_source))
                self.run_tool(
                    "compile-arena", "--root", str(root), "--experiment-id", "exp-neural-arena-2026-09",
                    "--arena", str(arena_source), "--recorded-at", "2026-09-23T15:00:00Z",
                    "--arena-started-at", "2026-09-23T13:00:00Z",
                    "--pipeline-ended-at", "2026-09-23T15:00:00Z",
                    "--candidate-pipeline-elapsed-seconds", "3600",
                    "--final-evaluation-elapsed-seconds", "7200",
                    "--total-experiment-elapsed-seconds", "10800",
                    "--raw-artifact-reference", "artifact:99/merged-arena.json",
                )
                roots.append(root)

            for relative_path in (
                Path("records/exp-neural-arena-2026-09.json"),
                Path("catalog.json"),
                Path("views/exp-neural-arena-2026-09.md"),
            ):
                self.assertEqual(
                    (roots[0] / relative_path).read_bytes(),
                    (roots[1] / relative_path).read_bytes(),
                )

    def test_merge_arena_optionally_compiles_its_completed_experiment_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            shards = Path(tmp) / "shards" / "shard-0"
            shards.mkdir(parents=True)
            (shards / "manifest.json").write_text(json.dumps(arena_shard_manifest()), encoding="utf-8")
            (shards / "traces.jsonl").write_text(
                "\n".join(json.dumps({"game_id": game_id, "history": []}) for game_id in ("game-1", "game-2")) + "\n",
                encoding="utf-8",
            )
            record = arena_planned_record()
            record["promotion_gate"]["snapshot"] = promotion_gate_snapshot()
            record_source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("write", "--root", str(root), "--record", str(record_source))

            subprocess.run(
                [
                    sys.executable, str(MERGE_TOOL), "--input-root", str(shards.parent), "--out", str(Path(tmp) / "merged"),
                    "--checkpoint-source", "artifact:42/value.pt", "--experiment-record-root", str(root),
                    "--experiment-id", "exp-neural-arena-2026-09", "--recorded-at", "2026-09-23T15:00:00Z",
                    "--arena-started-at", "2026-09-23T13:00:00Z",
                    "--pipeline-ended-at", "2026-09-23T15:00:00Z", "--candidate-pipeline-elapsed-seconds", "3600",
                    "--final-evaluation-elapsed-seconds", "7200", "--total-experiment-elapsed-seconds", "10800",
                    "--runner-type", "github_actions", "--hardware", "ubuntu-cpu", "--worker-count", "4",
                    "--champion-decision-time-budget-ms", "30000", "--challenger-decision-time-budget-ms", "30000",
                    "--unit-time-limit-ms", "30000",
                    "--raw-artifact-reference", "artifact:99/merged-arena.json",
                ],
                cwd=REPO_ROOT,
                text=True,
                capture_output=True,
                check=True,
            )

            stored = json.loads((root / "records/exp-neural-arena-2026-09.json").read_text())
            self.assertEqual(stored["status"], "completed")
            self.assertEqual(stored["promotion_gate"]["state"], "eligible_pass")
            self.assertEqual(stored["measurements"][0]["raw_metrics"]["game_accounting"]["resolved_games"], 2)

    def test_merge_arena_derives_lifecycle_timings_when_closing_a_fresh_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            record["promotion_gate"]["snapshot"] = promotion_gate_snapshot()
            plan_source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("start", "--root", str(root), "--plan", str(plan_source))
            cycle_source = self.write_input(
                Path(tmp),
                "training-cycle.json",
                {
                    "cycle_id": "training-01", "started_at": "2026-09-23T12:10:00Z", "ended_at": "2026-09-23T13:10:00Z",
                    "data_sources": [{"source_id": "self-play-01", "role": "self_play_training"}],
                    "data_volume": {"examples": 200, "epochs": 3}, "elapsed_seconds": 3600,
                    "diagnostics": {"validation_loss": 0.25}, "interim_result": "Trained candidate checkpoint.",
                    "identity": {"code_revision": "git:abcdef012345", "model_or_checkpoint": "artifact:42/value.pt"},
                    "raw_evidence": [{"reference": "artifact:3/training.json", "description": "Training metrics"}],
                },
            )
            self.run_tool("capture-cycle", "--root", str(root), "--experiment-id", record["experiment_id"], "--cycle", str(cycle_source))
            shards = Path(tmp) / "shards" / "shard-0"
            shards.mkdir(parents=True)
            (shards / "manifest.json").write_text(json.dumps(arena_shard_manifest()), encoding="utf-8")
            (shards / "traces.jsonl").write_text(
                "\n".join(json.dumps({"game_id": game_id, "history": []}) for game_id in ("game-1", "game-2")) + "\n",
                encoding="utf-8",
            )
            completed = subprocess.run(
                [
                    sys.executable, str(MERGE_TOOL), "--input-root", str(shards.parent), "--out", str(Path(tmp) / "merged"),
                    "--checkpoint-source", "artifact:42/value.pt", "--experiment-record-root", str(root),
                    "--experiment-id", record["experiment_id"], "--recorded-at", "2026-09-23T13:40:00Z",
                    "--arena-started-at", "2026-09-23T13:10:00Z", "--pipeline-ended-at", "2026-09-23T13:40:00Z",
                    "--raw-artifact-reference", "artifact:4/merged-arena.json", "--complete-experiment",
                    "--runner-type", "github_actions", "--hardware", "ubuntu-cpu", "--worker-count", "4",
                    "--champion-decision-time-budget-ms", "30000", "--challenger-decision-time-budget-ms", "30000",
                    "--unit-time-limit-ms", "30000",
                ],
                cwd=REPO_ROOT, text=True, capture_output=True, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            stored = json.loads((root / "records/exp-neural-arena-2026-09.json").read_text())
            self.assertEqual(stored["status"], "completed")
            self.assertEqual(stored["pipeline"]["candidate_pipeline_elapsed_seconds"], 3600)
            self.assertEqual(stored["pipeline"]["final_evaluation_elapsed_seconds"], 1800)
            self.assertEqual(stored["pipeline"]["total_experiment_elapsed_seconds"], 6000)

    def test_validator_rejects_missing_required_lifecycle_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            invalid = planned_record()
            del invalid["next_decision"]
            source = self.write_input(Path(tmp), "invalid.json", invalid)

            result = self.run_tool("validate", "--record", str(source), check=False)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("next_decision", result.stderr)

    def test_lifecycle_transition_updates_catalog_but_terminal_status_cannot_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = planned_record()
            source = self.write_input(Path(tmp), "record.json", record)
            self.run_tool("write", "--root", str(root), "--record", str(source))

            record["frozen_conditions"]["code_revision"] = "git:changed-after-planning"
            source.write_text(json.dumps(record), encoding="utf-8")
            result = self.run_tool("write", "--root", str(root), "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("frozen_conditions", result.stderr)
            record["frozen_conditions"]["code_revision"] = "git:0123456789abcdef"

            record["promotion_gate"]["snapshot"] = {"fixture": "post-hoc-gate"}
            source.write_text(json.dumps(record), encoding="utf-8")
            result = self.run_tool("write", "--root", str(root), "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("promotion_gate.snapshot", result.stderr)
            record["promotion_gate"]["snapshot"] = {"fixture": "micro-arena-v1"}

            record["next_decision"] = "Collect the candidate-pipeline timing metadata."
            source.write_text(json.dumps(record), encoding="utf-8")
            self.run_tool("write", "--root", str(root), "--record", str(source))
            catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(
                catalog["records"][0]["next_decision"],
                "Collect the candidate-pipeline timing metadata.",
            )

            record["status"] = "in_progress"
            source.write_text(json.dumps(record), encoding="utf-8")
            self.run_tool("write", "--root", str(root), "--record", str(source))

            record["status"] = "completed"
            record["measurements"] = [
                {
                    "measurement_id": "measurement-frozen-arena",
                    "recorded_at": "2026-09-23T15:00:00Z",
                    "raw_metrics": {"challenger_wins": 6},
                }
            ]
            record["data_sources"] = [
                {"source_id": "frozen-fast-arena-v1", "role": "familiar_evaluation"}
            ]
            record["raw_evidence"] = [
                {"reference": "artifact:123/arena.json", "description": "Merged Arena result"}
            ]
            record["promotion_gate"]["state"] = "diagnostic_only"
            record["promotion_gate"]["eligibility_assessment"] = diagnostic_gate_assessment()
            record["pipeline"].update(
                {
                    "ended_at": "2026-09-23T15:00:00Z",
                    "candidate_pipeline_elapsed_seconds": 3600,
                    "final_evaluation_elapsed_seconds": 7200,
                    "total_experiment_elapsed_seconds": 10800,
                    "cycles": [
                        {
                            "cycle_id": "cycle-frozen-arena",
                            "started_at": "2026-09-23T13:00:00Z",
                            "ended_at": "2026-09-23T15:00:00Z",
                            "data_volume": {"games": 8},
                            "elapsed_seconds": 7200,
                            "diagnostics": {"resolution_rate": 1.0},
                            "interim_result": "Arena measurement completed.",
                        }
                    ],
                }
            )
            source.write_text(json.dumps(record), encoding="utf-8")
            self.run_tool("write", "--root", str(root), "--record", str(source))

            record["status"] = "in_progress"
            source.write_text(json.dumps(record), encoding="utf-8")
            result = self.run_tool("write", "--root", str(root), "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("completed", result.stderr)

    def test_amendment_preserves_completed_measurements_and_regenerates_deterministic_view(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = planned_record()
            record["status"] = "completed"
            record["measurements"] = [
                {
                    "measurement_id": "measurement-frozen-arena",
                    "recorded_at": "2026-09-23T15:00:00Z",
                    "raw_metrics": {"challenger_wins": 6, "champion_wins": 2},
                }
            ]
            record["data_sources"] = [
                {"source_id": "frozen-fast-arena-v1", "role": "familiar_evaluation"}
            ]
            record["raw_evidence"] = [
                {"reference": "artifact:123/arena.json", "description": "Merged Arena result"}
            ]
            record["promotion_gate"]["state"] = "diagnostic_only"
            record["promotion_gate"]["eligibility_assessment"] = diagnostic_gate_assessment()
            record["pipeline"].update(
                {
                    "ended_at": "2026-09-23T15:00:00Z",
                    "candidate_pipeline_elapsed_seconds": 3600,
                    "final_evaluation_elapsed_seconds": 7200,
                    "total_experiment_elapsed_seconds": 10800,
                    "cycles": [
                        {
                            "cycle_id": "cycle-frozen-arena",
                            "started_at": "2026-09-23T13:00:00Z",
                            "ended_at": "2026-09-23T15:00:00Z",
                            "data_volume": {"games": 8},
                            "elapsed_seconds": 7200,
                            "diagnostics": {"resolution_rate": 1.0},
                            "interim_result": "Arena measurement completed.",
                        }
                    ],
                }
            )
            record["strongest_result"] = "6 challenger wins in the frozen Arena"
            source = self.write_input(Path(tmp), "completed.json", record)
            self.run_tool("write", "--root", str(root), "--record", str(source))

            amendment = {
                "amendment_id": "amd-2026-09-24-interpretation",
                "amended_at": "2026-09-24T08:30:00Z",
                "kind": "interpretation",
                "summary": "The result remains diagnostic pending a larger sample.",
                "interpretation": "Do not promote from this measurement.",
            }
            amendment_source = self.write_input(Path(tmp), "amendment.json", amendment)
            self.run_tool(
                "amend",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--amendment",
                str(amendment_source),
            )

            stored = json.loads(
                (root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(stored["measurements"], record["measurements"])
            self.assertEqual(stored["amendments"], [amendment])
            view_path = root / "views" / f"{record['experiment_id']}.md"
            first_view = view_path.read_text(encoding="utf-8")
            self.assertIn(amendment["summary"], first_view)
            self.run_tool("rebuild", "--root", str(root))
            self.assertEqual(view_path.read_text(encoding="utf-8"), first_view)

            correction = {
                "amendment_id": "amd-2026-09-25-metric-correction",
                "amended_at": "2026-09-25T08:30:00Z",
                "kind": "correction",
                "summary": "The champion-win count was transcribed incorrectly.",
                "measurement_correction": {
                    "measurement_id": "measurement-frozen-arena",
                    "corrected_fields": {"champion_wins": 1},
                    "reason": "The raw artifact has one corrected game row.",
                },
            }
            correction_source = self.write_input(Path(tmp), "correction.json", correction)
            self.run_tool(
                "amend",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--amendment",
                str(correction_source),
            )
            stored = json.loads(
                (root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(stored["measurements"], record["measurements"])
            self.assertEqual(stored["amendments"][-1]["measurement_correction"], correction["measurement_correction"])

            malformed = {**amendment, "amendment_id": "amd-2026-09-25-invalid", "next_decision": []}
            malformed_source = self.write_input(Path(tmp), "malformed-amendment.json", malformed)
            result = self.run_tool(
                "amend",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--amendment",
                str(malformed_source),
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("next_decision", result.stderr)

            malformed_correction = {
                **correction,
                "amendment_id": "amd-2026-09-26-invalid-correction",
                "measurement_correction": {"measurement_id": "unknown"},
            }
            malformed_correction_source = self.write_input(
                Path(tmp), "malformed-correction.json", malformed_correction
            )
            result = self.run_tool(
                "amend",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--amendment",
                str(malformed_correction_source),
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("measurement_correction", result.stderr)

    def test_amendment_updates_catalog_with_its_explicit_next_decision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = planned_record()
            source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("write", "--root", str(root), "--record", str(source))
            amendment = {
                "amendment_id": "amd-2026-09-24-next-decision",
                "amended_at": "2026-09-24T08:30:00Z",
                "kind": "decision",
                "summary": "The intended decision changed after design review.",
                "next_decision": "Collect timing metadata before running the Arena.",
            }
            amendment_source = self.write_input(Path(tmp), "amendment.json", amendment)
            self.run_tool(
                "amend",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--amendment",
                str(amendment_source),
            )
            catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog["records"][0]["next_decision"], amendment["next_decision"])

            record["amendments"] = []
            source.write_text(json.dumps(record), encoding="utf-8")
            result = self.run_tool("write", "--root", str(root), "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("amendments", result.stderr)

    def test_invalidated_record_requires_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            invalidated = planned_record()
            invalidated["status"] = "invalidated"
            source = self.write_input(Path(tmp), "invalidated.json", invalidated)

            result = self.run_tool("validate", "--record", str(source), check=False)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalidation_reason", result.stderr)

            invalidated["invalidation_reason"] = "The frozen ruleset was replaced before evaluation."
            source.write_text(json.dumps(invalidated), encoding="utf-8")
            self.run_tool("write", "--root", str(Path(tmp) / "records"), "--record", str(source))
            catalog = json.loads((Path(tmp) / "records" / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog["records"][0]["status"], "invalidated")

    def test_bind_arena_run_persists_one_matching_immutable_workflow_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            record["frozen_conditions"]["code_revision"] = f"git:{commit_sha}"
            source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("start", "--root", str(root), "--plan", str(source))

            self.run_tool(
                "bind-arena-run",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--source-run-id",
                "123456789",
                "--source-run-attempt",
                "2",
                "--commit-sha",
                commit_sha,
            )

            stored = json.loads(
                (root / "records" / f"{record['experiment_id']}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(stored["status"], "in_progress")
            self.assertEqual(
                stored["run_binding"],
                {
                    "workflow_name": "AI Arena",
                    "source_run_id": 123456789,
                    "source_run_attempt": 2,
                    "commit_sha": commit_sha,
                },
            )
            self.assertIn("Run binding", (root / "views" / f"{record['experiment_id']}.md").read_text())

    def test_bind_arena_run_rejects_a_malformed_or_wrong_revision_binding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            record["frozen_conditions"]["code_revision"] = f"git:{commit_sha}"
            source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("start", "--root", str(root), "--plan", str(source))

            malformed = self.run_tool(
                "bind-arena-run",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--source-run-id",
                "0",
                "--source-run-attempt",
                "1",
                "--commit-sha",
                commit_sha,
                check=False,
            )
            self.assertNotEqual(malformed.returncode, 0)
            self.assertIn("source_run_id", malformed.stderr)

            contradictory = self.run_tool(
                "bind-arena-run",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--source-run-id",
                "123456789",
                "--source-run-attempt",
                "1",
                "--commit-sha",
                "0123456789abcdef0123456789abcdef01234567",
                check=False,
            )
            self.assertNotEqual(contradictory.returncode, 0)
            self.assertIn("frozen_conditions.code_revision", contradictory.stderr)

    def test_validate_arena_receipt_rejects_a_binding_that_does_not_match_its_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            record["frozen_conditions"]["code_revision"] = f"git:{commit_sha}"
            source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("start", "--root", str(root), "--plan", str(source))
            self.run_tool(
                "bind-arena-run",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--source-run-id",
                "123456789",
                "--source-run-attempt",
                "2",
                "--commit-sha",
                commit_sha,
            )
            receipt = {
                "receipt_schema_version": 1,
                "experiment": {
                    "tracking_state": "planned",
                    "experiment_id": record["experiment_id"],
                },
                "source_run_id": 123456789,
                "source_run_attempt": 2,
                "commit_sha": commit_sha,
                "merged_artifact_name": "ai-arena-fast-4x4-17",
            }
            receipt_source = self.write_input(Path(tmp), "receipt.json", receipt)
            self.run_tool(
                "validate-arena-receipt",
                "--receipt",
                str(receipt_source),
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
            )

            receipt["source_run_attempt"] = 3
            receipt_source.write_text(json.dumps(receipt), encoding="utf-8")
            mismatch = self.run_tool(
                "validate-arena-receipt",
                "--receipt",
                str(receipt_source),
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                check=False,
            )
            self.assertNotEqual(mismatch.returncode, 0)
            self.assertIn("run_binding", mismatch.stderr)

    def test_binding_must_start_from_planned_and_receipts_require_an_active_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = arena_planned_record()
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            record["frozen_conditions"]["code_revision"] = f"git:{commit_sha}"
            source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("start", "--root", str(root), "--plan", str(source))

            record["status"] = "in_progress"
            source.write_text(json.dumps(record), encoding="utf-8")
            self.run_tool("write", "--root", str(root), "--record", str(source))
            late_binding = self.run_tool(
                "bind-arena-run",
                "--root",
                str(root),
                "--experiment-id",
                record["experiment_id"],
                "--source-run-id",
                "123456789",
                "--source-run-attempt",
                "2",
                "--commit-sha",
                commit_sha,
                check=False,
            )
            self.assertNotEqual(late_binding.returncode, 0)
            self.assertIn("planned records", late_binding.stderr)

            active_root = Path(tmp) / "active-experiment-records"
            record["status"] = "planned"
            source.write_text(json.dumps(record), encoding="utf-8")
            self.run_tool("start", "--root", str(active_root), "--plan", str(source))
            self.run_tool(
                "bind-arena-run",
                "--root",
                str(active_root),
                "--experiment-id",
                record["experiment_id"],
                "--source-run-id",
                "123456789",
                "--source-run-attempt",
                "2",
                "--commit-sha",
                commit_sha,
            )
            receipt = {
                "receipt_schema_version": 1,
                "experiment": {"tracking_state": "planned", "experiment_id": record["experiment_id"]},
                "source_run_id": 123456789,
                "source_run_attempt": 2,
                "commit_sha": commit_sha,
                "merged_artifact_name": "ai-arena-fast-4x4-17",
            }
            receipt_source = self.write_input(Path(tmp), "receipt.json", receipt)
            self.run_tool(
                "invalidate",
                "--root",
                str(active_root),
                "--experiment-id",
                record["experiment_id"],
                "--reason",
                "The manual Arena attempt failed before evidence was produced.",
            )
            inactive = self.run_tool(
                "validate-arena-receipt",
                "--receipt",
                str(receipt_source),
                "--root",
                str(active_root),
                "--experiment-id",
                record["experiment_id"],
                check=False,
            )
            self.assertNotEqual(inactive.returncode, 0)
            self.assertIn("in-progress", inactive.stderr)

    def test_completed_record_requires_gate_verdict_and_finished_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            completed = planned_record()
            completed["status"] = "completed"
            completed["measurements"] = [
                {
                    "measurement_id": "measurement-arena",
                    "recorded_at": "2026-09-23T15:00:00Z",
                    "raw_metrics": {"games": 8},
                }
            ]
            completed["data_sources"] = [
                {"source_id": "frozen-fast-arena-v1", "role": "familiar_evaluation"}
            ]
            completed["raw_evidence"] = [
                {"reference": "artifact:123/arena.json", "description": "Merged Arena result"}
            ]
            source = self.write_input(Path(tmp), "completed.json", completed)
            result = self.run_tool("validate", "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("promotion_gate.state", result.stderr)

            completed["promotion_gate"]["state"] = "diagnostic_only"
            source.write_text(json.dumps(completed), encoding="utf-8")
            result = self.run_tool("validate", "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("eligibility_assessment", result.stderr)

            completed["promotion_gate"]["eligibility_assessment"] = diagnostic_gate_assessment()
            completed["promotion_gate"]["state"] = "eligible_pass"
            source.write_text(json.dumps(completed), encoding="utf-8")
            result = self.run_tool("validate", "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must match", result.stderr)

            completed["promotion_gate"]["state"] = "diagnostic_only"
            source.write_text(json.dumps(completed), encoding="utf-8")
            result = self.run_tool("validate", "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("pipeline.ended_at", result.stderr)

    def test_timestamps_and_recorded_measurements_are_immutable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            invalid_timestamp = planned_record()
            invalid_timestamp["created_at"] = "not-a-timestamp"
            invalid_source = self.write_input(Path(tmp), "invalid-timestamp.json", invalid_timestamp)
            result = self.run_tool("validate", "--record", str(invalid_source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("created_at", result.stderr)

            root = Path(tmp) / "experiment-records"
            record = planned_record()
            source = self.write_input(Path(tmp), "record.json", record)
            self.run_tool("write", "--root", str(root), "--record", str(source))
            record["status"] = "in_progress"
            record["measurements"] = [
                {
                    "measurement_id": "measurement-interim",
                    "recorded_at": "2026-09-23T13:00:00Z",
                    "raw_metrics": {"games": 2},
                }
            ]
            source.write_text(json.dumps(record), encoding="utf-8")
            self.run_tool("write", "--root", str(root), "--record", str(source))
            record["measurements"][0]["raw_metrics"]["games"] = 3
            source.write_text(json.dumps(record), encoding="utf-8")
            result = self.run_tool("write", "--root", str(root), "--record", str(source), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("measurements", result.stderr)

    def test_rebuild_rejects_mismatched_record_paths_and_prunes_stale_views(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "experiment-records"
            record = planned_record()
            source = self.write_input(Path(tmp), "planned.json", record)
            self.run_tool("write", "--root", str(root), "--record", str(source))

            stale_view = root / "views" / "orphan.md"
            stale_view.write_text("stale", encoding="utf-8")
            self.run_tool("rebuild", "--root", str(root))
            self.assertFalse(stale_view.exists())

            mismatched_path = root / "records" / "wrong-name.json"
            mismatched_path.write_text(json.dumps(record), encoding="utf-8")
            result = self.run_tool("rebuild", "--root", str(root), check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("filename", result.stderr)


if __name__ == "__main__":
    unittest.main()
