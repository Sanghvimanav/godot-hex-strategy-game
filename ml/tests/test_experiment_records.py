import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "hex-strategy-game" / "tools" / "experiment_records.py"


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
        path = directory / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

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
