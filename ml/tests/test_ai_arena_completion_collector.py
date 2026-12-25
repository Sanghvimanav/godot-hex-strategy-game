import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Optional


REPO_ROOT = Path(__file__).resolve().parents[2]
RECORD_TOOL = REPO_ROOT / "hex-strategy-game" / "tools" / "experiment_records.py"
COLLECTOR = REPO_ROOT / "hex-strategy-game" / "tools" / "collect_ai_arena_completion.py"
RECOVERY = REPO_ROOT / "hex-strategy-game" / "tools" / "recover_ai_arena_completions.py"


def planned_record(commit_sha: str) -> dict:
    return {
        "record_schema_version": 1,
        "experiment_id": "exp-neural-arena-2026-09",
        "created_at": "2026-09-23T12:00:00Z",
        "status": "planned",
        "hypothesis": "Measure the Challenger AI against the Handwritten evaluator.",
        "controlled_change": "Use the frozen Arena configuration.",
        "frozen_conditions": {
            "code_revision": f"git:{commit_sha}",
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
        "authorship": {"hypothesis": "agent", "interpretation": "agent", "next_decision": "agent"},
        "interpretation": "Awaiting measured evidence.",
        "next_decision": "Review the measured Arena outcome.",
        "evidence_quality": "not_yet_measured",
        "promotion_gate": {
            "gate_version": "phase-1-v1",
            "state": "not_assessed",
            "snapshot": {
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
            },
        },
        "measurements": [],
        "amendments": [],
    }


def merged_arena(commit_sha: str) -> dict:
    return {
        "manifest_schema_version": 1,
        "arena_suite_version": "arena-v7",
        "preset": "fast",
        "seed_base": 77,
        "code_revision": f"git:{commit_sha}",
        "rules_version": "rules-v1",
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
        "games": [{"raw_trace": "must-not-be-embedded"}],
    }


class AiArenaCompletionCollectorTests(unittest.TestCase):
    def run_command(self, *command: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(command, cwd=REPO_ROOT, text=True, capture_output=True, check=check)

    def write_json(self, directory: Path, name: str, value: dict) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def bind_plan(self, root: Path, plan: Path, commit_sha: str) -> None:
        self.run_command(sys.executable, str(RECORD_TOOL), "start", "--root", str(root), "--plan", str(plan))
        self.run_command(
            sys.executable, str(RECORD_TOOL), "bind-arena-run", "--root", str(root),
            "--experiment-id", "exp-neural-arena-2026-09", "--source-run-id", "123456789",
            "--source-run-attempt", "1", "--commit-sha", commit_sha,
        )

    def recovery_source_run(self, commit_sha: str, conclusion: str = "success") -> dict:
        return {
            "workflow_name": "AI Arena",
            "event_name": "workflow_dispatch",
            "conclusion": conclusion,
            "source_run_id": 123456789,
            "source_run_attempt": 1,
            "commit_sha": commit_sha,
            "merged_artifact": {
                "id": 9988,
                "name": "ai-arena-fast-4x4-17",
                "url": "https://github.example/actions/artifacts/9988",
            },
            "recorded_at": "2026-09-23T13:30:00Z",
            "arena_started_at": "2026-09-23T12:10:00Z",
            "pipeline_ended_at": "2026-09-23T13:30:00Z",
        }

    def run_recovery(self, root: Path, source_runs: Path, artifacts: Path, now: str) -> None:
        self.run_command(
            sys.executable, str(RECOVERY), "--root", str(root), "--source-runs", str(source_runs),
            "--artifacts-root", str(artifacts), "--now", now,
        )

    def completion(self, commit_sha: str) -> dict:
        return {
            "workflow_name": "AI Arena",
            "event_name": "workflow_dispatch",
            "conclusion": "success",
            "source_run_id": 123456789,
            "source_run_attempt": 1,
            "commit_sha": commit_sha,
            "merged_artifact": {
                "id": 9988,
                "name": "ai-arena-fast-4x4-17",
                "url": "https://github.example/actions/artifacts/9988",
            },
            "recorded_at": "2026-09-23T13:30:00Z",
            "arena_started_at": "2026-09-23T12:10:00Z",
            "pipeline_ended_at": "2026-09-23T13:30:00Z",
        }

    def untracked_receipt(self, commit_sha: str, inputs: Optional[dict] = None) -> dict:
        receipt = {
            "receipt_schema_version": 1,
            "experiment": {"tracking_state": "untracked", "experiment_id": None},
            "source_run_id": 123456789,
            "source_run_attempt": 1,
            "commit_sha": commit_sha,
            "merged_artifact_name": "ai-arena-fast-4x4-17",
        }
        if inputs is not None:
            receipt["arena_inputs"] = inputs
        return receipt

    def test_recovery_keeps_temporary_missing_evidence_in_progress_then_completes_once_available(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            artifacts = temporary / "artifacts"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            sources = self.write_json(
                temporary, "source-runs.json", {"workflow_runs": [self.recovery_source_run(commit_sha)]}
            )
            self.bind_plan(root, plan, commit_sha)

            self.run_recovery(root, sources, artifacts, "2026-09-24T13:30:00Z")
            record_path = root / "records" / "exp-neural-arena-2026-09.json"
            self.assertEqual(json.loads(record_path.read_text(encoding="utf-8"))["status"], "in_progress")

            recovered = artifacts / "123456789"
            self.write_json(
                recovered, "receipt.json",
                {
                    "receipt_schema_version": 1,
                    "experiment": {"tracking_state": "planned", "experiment_id": "exp-neural-arena-2026-09"},
                    "source_run_id": 123456789,
                    "source_run_attempt": 1,
                    "commit_sha": commit_sha,
                    "merged_artifact_name": "ai-arena-fast-4x4-17",
                },
            )
            self.write_json(recovered, "manifest.json", merged_arena(commit_sha))

            self.run_recovery(root, sources, artifacts, "2026-09-24T19:30:00Z")
            self.run_recovery(root, sources, artifacts, "2026-09-25T01:30:00Z")
            record = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "completed")
            self.assertEqual(len(record["measurements"]), 1)
            self.assertTrue((root / "evidence" / "exp-neural-arena-2026-09.json").exists())

    def test_recovery_invalidates_successful_run_after_evidence_retention_expires(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            sources = self.write_json(
                temporary, "source-runs.json", {"workflow_runs": [self.recovery_source_run(commit_sha)]}
            )
            self.bind_plan(root, plan, commit_sha)

            self.run_recovery(root, sources, temporary / "artifacts", "2026-10-08T13:30:01Z")
            record = json.loads((root / "records" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "invalidated")
            self.assertIn("evidence unavailable", record["invalidation_reason"])

    def test_recovery_invalidates_failed_run_without_measured_arena_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            sources = self.write_json(
                temporary,
                "source-runs.json",
                {"workflow_runs": [self.recovery_source_run(commit_sha, conclusion="failure")]},
            )
            self.bind_plan(root, plan, commit_sha)

            self.run_recovery(root, sources, temporary / "artifacts", "2026-09-24T13:30:00Z")
            record = json.loads((root / "records" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "invalidated")
            self.assertIn("no measured Arena evidence", record["invalidation_reason"])

    def test_recovery_collects_measured_evidence_from_a_failed_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            artifacts = temporary / "artifacts" / "123456789"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            sources = self.write_json(
                temporary,
                "source-runs.json",
                {"workflow_runs": [self.recovery_source_run(commit_sha, conclusion="failure")]},
            )
            self.bind_plan(root, plan, commit_sha)
            self.write_json(
                artifacts,
                "receipt.json",
                {
                    "receipt_schema_version": 1,
                    "experiment": {"tracking_state": "planned", "experiment_id": "exp-neural-arena-2026-09"},
                    "source_run_id": 123456789,
                    "source_run_attempt": 1,
                    "commit_sha": commit_sha,
                    "merged_artifact_name": "ai-arena-fast-4x4-17",
                },
            )
            self.write_json(artifacts, "manifest.json", merged_arena(commit_sha))

            self.run_recovery(root, sources, temporary / "artifacts", "2026-09-24T13:30:00Z")
            record = json.loads((root / "records" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "completed")

    def test_recovery_leaves_a_still_running_attempt_in_progress(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            source = self.recovery_source_run(commit_sha)
            source["conclusion"] = None
            sources = self.write_json(temporary, "source-runs.json", {"workflow_runs": [source]})
            self.bind_plan(root, plan, commit_sha)

            self.run_recovery(root, sources, temporary / "artifacts", "2026-09-24T13:30:00Z")
            record = json.loads((root / "records" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "in_progress")

    def test_trusted_planned_completion_updates_canonical_history_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            receipt = self.write_json(
                temporary,
                "receipt.json",
                {
                    "receipt_schema_version": 1,
                    "experiment": {"tracking_state": "planned", "experiment_id": "exp-neural-arena-2026-09"},
                    "source_run_id": 123456789,
                    "source_run_attempt": 1,
                    "commit_sha": commit_sha,
                    "merged_artifact_name": "ai-arena-fast-4x4-17",
                },
            )
            arena = self.write_json(temporary, "manifest.json", merged_arena(commit_sha))
            completion = self.write_json(
                temporary,
                "completion.json",
                {
                    "workflow_name": "AI Arena",
                    "event_name": "workflow_dispatch",
                    "conclusion": "success",
                    "source_run_id": 123456789,
                    "source_run_attempt": 1,
                    "commit_sha": commit_sha,
                    "merged_artifact": {
                        "id": 9988,
                        "name": "ai-arena-fast-4x4-17",
                        "url": "https://github.example/actions/artifacts/9988",
                    },
                    "recorded_at": "2026-09-23T13:30:00Z",
                    "arena_started_at": "2026-09-23T12:10:00Z",
                    "pipeline_ended_at": "2026-09-23T13:30:00Z",
                },
            )
            self.run_command(sys.executable, str(RECORD_TOOL), "start", "--root", str(root), "--plan", str(plan))
            self.run_command(
                sys.executable, str(RECORD_TOOL), "bind-arena-run", "--root", str(root),
                "--experiment-id", "exp-neural-arena-2026-09", "--source-run-id", "123456789",
                "--source-run-attempt", "1", "--commit-sha", commit_sha,
            )

            command = (
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion),
            )
            self.run_command(*command)
            self.run_command(*command)

            record = json.loads((root / "records" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))
            catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
            view = (root / "views" / "exp-neural-arena-2026-09.md").read_text(encoding="utf-8")
            manifest = json.loads((root / "evidence" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))

            self.assertEqual(record["status"], "completed")
            self.assertEqual(len(record["measurements"]), 1)
            self.assertEqual(catalog["records"][0]["status"], "completed")
            self.assertIn("Status: completed", view)
            self.assertEqual(manifest["experiment_id"], record["experiment_id"])
            self.assertEqual(manifest["source_run"]["artifact"]["id"], 9988)
            self.assertEqual(manifest["digests"]["merged_arena_manifest_sha256"], hashlib.sha256(arena.read_bytes()).hexdigest())
            self.assertEqual(manifest["digests"]["lifecycle_receipt_sha256"], hashlib.sha256(receipt.read_bytes()).hexdigest())
            self.assertNotIn("raw_trace", json.dumps(manifest))
            self.assertNotIn("model_or_checkpoint", json.dumps(manifest))
            self.assertNotIn("artifact:42/value.pt", json.dumps(manifest))
            self.assertNotIn("interpretation", manifest)

    def test_mismatched_frozen_execution_evidence_invalidates_the_planned_record(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            receipt = self.write_json(
                temporary,
                "receipt.json",
                {
                    "receipt_schema_version": 1,
                    "experiment": {"tracking_state": "planned", "experiment_id": "exp-neural-arena-2026-09"},
                    "source_run_id": 123456789,
                    "source_run_attempt": 1,
                    "commit_sha": commit_sha,
                    "merged_artifact_name": "ai-arena-fast-4x4-17",
                },
            )
            artifact = merged_arena(commit_sha)
            artifact["execution_provenance"]["worker_count"] = 5
            arena = self.write_json(temporary, "manifest.json", artifact)
            completion = self.write_json(
                temporary,
                "completion.json",
                {
                    "workflow_name": "AI Arena", "event_name": "workflow_dispatch", "conclusion": "success",
                    "source_run_id": 123456789, "source_run_attempt": 1, "commit_sha": commit_sha,
                    "merged_artifact": {"id": 9988, "name": "ai-arena-fast-4x4-17", "url": "https://github.example/actions/artifacts/9988"},
                    "recorded_at": "2026-09-23T13:30:00Z", "arena_started_at": "2026-09-23T12:10:00Z",
                    "pipeline_ended_at": "2026-09-23T13:30:00Z",
                },
            )
            self.run_command(sys.executable, str(RECORD_TOOL), "start", "--root", str(root), "--plan", str(plan))
            self.run_command(
                sys.executable, str(RECORD_TOOL), "bind-arena-run", "--root", str(root),
                "--experiment-id", "exp-neural-arena-2026-09", "--source-run-id", "123456789",
                "--source-run-attempt", "1", "--commit-sha", commit_sha,
            )

            result = self.run_command(
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion), check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            record = json.loads((root / "records" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "invalidated")
            self.assertIn("matching_execution_worker_count", record["invalidation_reason"])
            self.assertTrue(
                (root / "records" / "exp-backfill-ai-arena-run-123456789-attempt-1.json").exists()
            )

    def test_supported_untracked_completion_creates_one_deterministic_inferred_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            receipt = self.write_json(
                temporary,
                "receipt.json",
                self.untracked_receipt(
                    commit_sha,
                    {
                        "preset": "fast",
                        "champion_evaluator": "handwritten",
                        "challenger_evaluator": "neural",
                    },
                ),
            )
            arena = self.write_json(temporary, "manifest.json", merged_arena(commit_sha))
            completion = self.write_json(temporary, "completion.json", self.completion(commit_sha))
            command = (
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion),
            )

            self.run_command(*command)
            self.run_command(*command)

            backfill_id = "exp-backfill-ai-arena-run-123456789-attempt-1"
            record = json.loads((root / "records" / f"{backfill_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "completed")
            self.assertEqual(record["backfill"]["kind"], "untracked")
            self.assertEqual(record["backfill"]["question"]["provenance"], "inferred_from_receipt")
            self.assertIsNone(record["backfill"]["original_experiment_id"])
            self.assertTrue((root / "evidence" / f"{backfill_id}.json").exists())

    def test_supported_untracked_completion_marks_question_unknown_when_receipt_cannot_support_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            receipt = self.write_json(temporary, "receipt.json", self.untracked_receipt(commit_sha))
            arena = self.write_json(temporary, "manifest.json", merged_arena(commit_sha))
            completion = self.write_json(temporary, "completion.json", self.completion(commit_sha))

            self.run_command(
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion),
            )

            record = json.loads(
                (root / "records" / "exp-backfill-ai-arena-run-123456789-attempt-1.json").read_text(encoding="utf-8")
            )
            self.assertEqual(record["backfill"]["question"]["provenance"], "unknown")
            self.assertEqual(record["backfill"]["question"]["value"], "unknown")

    def test_supported_untracked_completion_marks_question_unknown_when_receipt_disagrees_with_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            receipt = self.write_json(
                temporary,
                "receipt.json",
                self.untracked_receipt(
                    commit_sha,
                    {"preset": "full", "champion_evaluator": "handwritten", "challenger_evaluator": "neural"},
                ),
            )
            arena = self.write_json(temporary, "manifest.json", merged_arena(commit_sha))
            completion = self.write_json(temporary, "completion.json", self.completion(commit_sha))

            self.run_command(
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion),
            )

            record = json.loads(
                (root / "records" / "exp-backfill-ai-arena-run-123456789-attempt-1.json").read_text(encoding="utf-8")
            )
            self.assertEqual(record["backfill"]["question"], {"provenance": "unknown", "value": "unknown"})

    def test_supported_untracked_completion_marks_missing_execution_facts_not_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            receipt = self.write_json(temporary, "receipt.json", self.untracked_receipt(commit_sha))
            artifact = merged_arena(commit_sha)
            artifact.pop("execution_provenance")
            arena = self.write_json(temporary, "manifest.json", artifact)
            completion = self.write_json(temporary, "completion.json", self.completion(commit_sha))

            self.run_command(
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion),
            )

            record = json.loads(
                (root / "records" / "exp-backfill-ai-arena-run-123456789-attempt-1.json").read_text(encoding="utf-8")
            )
            self.assertEqual(record["frozen_conditions"]["execution"]["worker_count"], "not_recorded")
            self.assertEqual(record["frozen_conditions"]["execution"]["decision_time_budget_ms"], "not_recorded")

    def test_contradictory_planned_completion_invalidates_the_plan_and_links_an_observed_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            plan = self.write_json(temporary, "plan.json", planned_record(commit_sha))
            receipt = self.write_json(
                temporary,
                "receipt.json",
                {
                    "receipt_schema_version": 1,
                    "experiment": {"tracking_state": "planned", "experiment_id": "exp-neural-arena-2026-09"},
                    "source_run_id": 123456789,
                    "source_run_attempt": 1,
                    "commit_sha": commit_sha,
                    "merged_artifact_name": "ai-arena-fast-4x4-17",
                },
            )
            artifact = merged_arena(commit_sha)
            artifact["execution_provenance"]["worker_count"] = 5
            arena = self.write_json(temporary, "manifest.json", artifact)
            completion = self.write_json(temporary, "completion.json", self.completion(commit_sha))
            self.bind_plan(root, plan, commit_sha)

            self.run_command(
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion),
            )

            original = json.loads((root / "records" / "exp-neural-arena-2026-09.json").read_text(encoding="utf-8"))
            backfill = json.loads(
                (root / "records" / "exp-backfill-ai-arena-run-123456789-attempt-1.json").read_text(encoding="utf-8")
            )
            self.assertEqual(original["status"], "invalidated")
            self.assertIn("matching_execution_worker_count", original["invalidation_reason"])
            self.assertIn("exp-backfill-ai-arena-run-123456789-attempt-1", original["amendments"][-1]["summary"])
            self.assertEqual(backfill["backfill"]["kind"], "frozen_conditions_contradiction")
            self.assertEqual(backfill["backfill"]["original_experiment_id"], original["experiment_id"])
            self.assertEqual(backfill["frozen_conditions"]["execution"]["worker_count"], 5)

    def test_untracked_pairing_outside_the_initial_boundary_is_flagged_without_a_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            receipt = self.write_json(temporary, "receipt.json", self.untracked_receipt(commit_sha))
            artifact = merged_arena(commit_sha)
            artifact["challenger_evaluator"] = "handwritten"
            arena = self.write_json(temporary, "manifest.json", artifact)
            completion = self.write_json(temporary, "completion.json", self.completion(commit_sha))

            self.run_command(
                sys.executable, str(COLLECTOR), "--root", str(root), "--receipt", str(receipt),
                "--arena", str(arena), "--completion", str(completion),
            )

            self.assertFalse((root / "records").exists())
            flag = json.loads(
                (root / "flags" / "untracked-ai-arena-run-123456789-attempt-1.json").read_text(encoding="utf-8")
            )
            self.assertEqual(flag["status"], "flagged_outside_initial_backfill_scope")
            self.assertNotIn("question", flag)

    def test_recovery_replays_supported_untracked_evidence_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            root = temporary / "experiment-records"
            artifacts = temporary / "artifacts" / "123456789"
            commit_sha = "abcdef0123456789abcdef0123456789abcdef01"
            sources = self.write_json(
                temporary, "source-runs.json", {"workflow_runs": [self.recovery_source_run(commit_sha)]}
            )
            self.write_json(artifacts, "receipt.json", self.untracked_receipt(commit_sha))
            self.write_json(artifacts, "manifest.json", merged_arena(commit_sha))

            self.run_recovery(root, sources, temporary / "artifacts", "2026-09-24T13:30:00Z")
            self.run_recovery(root, sources, temporary / "artifacts", "2026-09-24T19:30:00Z")

            self.assertTrue(
                (root / "records" / "exp-backfill-ai-arena-run-123456789-attempt-1.json").exists()
            )


if __name__ == "__main__":
    unittest.main()
