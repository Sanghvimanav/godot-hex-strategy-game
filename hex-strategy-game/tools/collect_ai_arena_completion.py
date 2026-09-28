#!/usr/bin/env python3
"""Collect one trusted planned AI Arena completion into canonical Experiment history.

This adapter intentionally owns workflow-shaped evidence only. Record validation
and mutation remain in the public ``experiment_records.py`` command interface.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


RECORD_TOOL = Path(__file__).with_name("experiment_records.py")


class CollectionError(ValueError):
    """Raised when a completed workflow cannot be safely consolidated."""


class RecordToolError(CollectionError):
    """Expose a stable public record-tool failure status to the collector."""

    def __init__(self, message: str, returncode: int):
        super().__init__(message)
        self.returncode = returncode


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise CollectionError(f"missing JSON file: {path}") from error
    except json.JSONDecodeError as error:
        raise CollectionError(f"invalid JSON in {path}: {error.msg}") from error
    if not isinstance(value, dict):
        raise CollectionError(f"JSON file must contain an object: {path}")
    return value


def require_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CollectionError(f"{field} must be a non-empty string")
    return value


def require_positive_integer(value: Any, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise CollectionError(f"{field} must be a positive integer")
    return value


def validate_completion_metadata(value: dict[str, Any], receipt: dict[str, Any]) -> dict[str, Any]:
    if value.get("workflow_name") != "AI Arena":
        raise CollectionError("only the AI Arena workflow can be collected")
    if value.get("event_name") != "workflow_dispatch":
        raise CollectionError("only manually dispatched AI Arena runs are trusted")
    if value.get("conclusion") not in {"success", "failure"}:
        raise CollectionError("only successful or evidence-producing failed AI Arena runs can be collected")
    for field in ("source_run_id", "source_run_attempt"):
        observed = require_positive_integer(value.get(field), f"completion.{field}")
        if observed != receipt[field]:
            raise CollectionError(f"completion.{field} does not match the lifecycle receipt")
    if require_string(value.get("commit_sha"), "completion.commit_sha") != receipt["commit_sha"]:
        raise CollectionError("completion.commit_sha does not match the lifecycle receipt")
    artifact = value.get("merged_artifact")
    if not isinstance(artifact, dict):
        raise CollectionError("completion.merged_artifact must be an object")
    require_positive_integer(artifact.get("id"), "completion.merged_artifact.id")
    if require_string(artifact.get("name"), "completion.merged_artifact.name") != receipt["merged_artifact_name"]:
        raise CollectionError("completion merged artifact name does not match the lifecycle receipt")
    require_string(artifact.get("url"), "completion.merged_artifact.url")
    for field in ("recorded_at", "arena_started_at", "pipeline_ended_at"):
        require_string(value.get(field), f"completion.{field}")
    return value


def run_record_tool(*arguments: str) -> None:
    result = subprocess.run(
        [sys.executable, str(RECORD_TOOL), *arguments], text=True, capture_output=True, check=False
    )
    if result.returncode:
        message = result.stderr.strip() or result.stdout.strip() or "Experiment record command failed"
        raise RecordToolError(message, result.returncode)


def run_record_tool_with_json(arguments: tuple[str, ...], value: dict[str, Any]) -> None:
    """Pass a generated record-contract payload through its public file interface."""

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8") as source:
        json.dump(value, source)
        source.flush()
        run_record_tool(*arguments, source.name)


def read_record(root: Path, experiment_id: str) -> dict[str, Any]:
    return load_json(root / "records" / f"{experiment_id}.json")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest_frozen_provenance(record: dict[str, Any]) -> dict[str, Any]:
    """Return frozen provenance without copying the forbidden checkpoint reference."""

    conditions = record["frozen_conditions"]
    challenger = conditions["challenger"]
    return {
        "code_revision": conditions["code_revision"],
        "rules_version": conditions["rules_version"],
        "fixture_or_seed_source": conditions["fixture_or_seed_source"],
        "challenger": {
            "kind": challenger["kind"],
            "identifier": challenger["identifier"],
            "configuration": challenger["configuration"],
        },
        "handwritten_evaluator": conditions["handwritten_evaluator"],
        "execution": conditions["execution"],
    }


def evidence_manifest(
    record: dict[str, Any], receipt_path: Path, arena_path: Path, completion: dict[str, Any]
) -> dict[str, Any]:
    artifact = completion["merged_artifact"]
    return {
        "evidence_manifest_schema_version": 1,
        "experiment_id": record["experiment_id"],
        "immutable": True,
        "frozen_provenance": manifest_frozen_provenance(record),
        "source_run": {
            "workflow_name": completion["workflow_name"],
            "id": completion["source_run_id"],
            "attempt": completion["source_run_attempt"],
            "commit_sha": completion["commit_sha"],
            "artifact": {"id": artifact["id"], "name": artifact["name"], "url": artifact["url"]},
        },
        "digests": {
            "merged_arena_manifest_sha256": digest(arena_path),
            "lifecycle_receipt_sha256": digest(receipt_path),
        },
        "normalized_metrics": record["measurements"][-1]["raw_metrics"],
    }


def write_immutable_manifest(path: Path, manifest: dict[str, Any]) -> None:
    serialized = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != serialized:
            raise CollectionError(f"immutable Evidence manifest already differs: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(serialized, encoding="utf-8")


def backfill_id(receipt: dict[str, Any]) -> str:
    return f"exp-backfill-ai-arena-run-{receipt['source_run_id']}-attempt-{receipt['source_run_attempt']}"


def supported_backfill_pairing(arena: dict[str, Any]) -> bool:
    return arena.get("challenger_evaluator") == "neural" and arena.get("champion_evaluator") == "handwritten"


def observed_string(value: Any) -> str:
    return value if isinstance(value, str) and value.strip() else "not_recorded"


def observed_execution(arena: dict[str, Any]) -> dict[str, Any]:
    execution = arena.get("execution_provenance")
    if not isinstance(execution, dict):
        execution = {}
    worker_count = execution.get("worker_count")
    if not isinstance(worker_count, int) or isinstance(worker_count, bool) or worker_count < 1:
        worker_count = "not_recorded"
    decision_budget = execution.get("challenger_decision_time_budget_ms")
    if not isinstance(decision_budget, (int, float)) or isinstance(decision_budget, bool) or decision_budget <= 0:
        decision_budget = "not_recorded"
    return {
        "runner_type": observed_string(execution.get("runner_type")),
        "hardware": observed_string(execution.get("hardware")),
        "worker_count": worker_count,
        "decision_time_budget_ms": decision_budget,
    }


def default_promotion_gate() -> dict[str, Any]:
    return {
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
    }


def inferred_question(receipt: dict[str, Any], arena: dict[str, Any]) -> dict[str, str]:
    inputs = receipt.get("arena_inputs")
    if not isinstance(inputs, dict):
        return {"provenance": "unknown", "value": "unknown"}
    if (
        inputs.get("champion_evaluator") != "handwritten"
        or inputs.get("challenger_evaluator") != "neural"
        or not isinstance(inputs.get("preset"), str)
        or not inputs["preset"].strip()
        or inputs["preset"] != arena.get("preset")
        or inputs["champion_evaluator"] != arena.get("champion_evaluator")
        or inputs["challenger_evaluator"] != arena.get("challenger_evaluator")
    ):
        return {"provenance": "unknown", "value": "unknown"}
    return {
        "provenance": "inferred_from_receipt",
        "value": (
            "Whether the neural Challenger AI can outperform the Handwritten evaluator "
            f"in the {inputs['preset']} AI Arena."
        ),
    }


def backfill_record(
    receipt: dict[str, Any], arena: dict[str, Any], completion: dict[str, Any], kind: str,
    original_experiment_id: str | None,
) -> dict[str, Any]:
    """Build a clearly labelled record from observed, not planned, Arena facts."""

    source_id = f"{observed_string(arena.get('arena_suite_version'))}:{observed_string(arena.get('preset'))}:{arena.get('seed_base', 'not_recorded')}"
    challenger_settings = arena.get("challenger_settings") if isinstance(arena.get("challenger_settings"), dict) else {}
    champion_settings = arena.get("champion_settings") if isinstance(arena.get("champion_settings"), dict) else {}
    question = inferred_question(receipt, arena)
    return {
        "record_schema_version": 1,
        "experiment_id": backfill_id(receipt),
        "created_at": completion["arena_started_at"],
        "status": "planned",
        "hypothesis": (
            f"Backfill question ({question['provenance']}): {question['value']}"
        ),
        "controlled_change": "Retrospectively capture the actual observed AI Arena comparison without presenting it as planned evidence.",
        "frozen_conditions": {
            "code_revision": observed_string(arena.get("code_revision")),
            "rules_version": observed_string(arena.get("rules_version")),
            "fixture_or_seed_source": source_id,
            "challenger": {
                "kind": "neural",
                "identifier": observed_string(arena.get("challenger_profile")),
                "model_or_checkpoint": observed_string(arena.get("checkpoint_source")),
                "configuration": json.dumps(challenger_settings, sort_keys=True, separators=(",", ":")),
            },
            "handwritten_evaluator": {
                "identifier": observed_string(arena.get("champion_profile")),
                "configuration": json.dumps(champion_settings, sort_keys=True, separators=(",", ":")),
            },
            "execution": observed_execution(arena),
        },
        "backfill": {
            "kind": kind,
            "source_run": {
                "workflow_name": "AI Arena",
                "id": receipt["source_run_id"],
                "attempt": receipt["source_run_attempt"],
            },
            "source_artifact_reference": completion["merged_artifact"]["url"],
            "original_experiment_id": original_experiment_id,
            "question": question,
        },
        "data_sources": [],
        "raw_evidence": [],
        "pipeline": {
            "started_at": completion["arena_started_at"],
            "candidate_pipeline_elapsed_seconds": None,
            "final_evaluation_elapsed_seconds": None,
            "total_experiment_elapsed_seconds": None,
            "cycles": [],
        },
        "authorship": {"hypothesis": "agent", "interpretation": "agent", "next_decision": "agent"},
        "interpretation": "Retrospective evidence was captured without a valid pre-run plan.",
        "next_decision": "Review this diagnostic Backfill before planning any follow-up Experiment.",
        "evidence_quality": "not_yet_measured",
        "promotion_gate": default_promotion_gate(),
        "measurements": [],
        "amendments": [],
    }


def write_outside_scope_flag(root: Path, receipt: dict[str, Any], arena: dict[str, Any]) -> None:
    path = root / "flags" / f"untracked-ai-arena-run-{receipt['source_run_id']}-attempt-{receipt['source_run_attempt']}.json"
    flag = {
        "status": "flagged_outside_initial_backfill_scope",
        "source_run": {"workflow_name": "AI Arena", "id": receipt["source_run_id"], "attempt": receipt["source_run_attempt"]},
        "observed_pairing": {
            "champion_evaluator": arena.get("champion_evaluator"),
            "challenger_evaluator": arena.get("challenger_evaluator"),
        },
    }
    serialized = json.dumps(flag, indent=2, sort_keys=True) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != serialized:
        raise CollectionError(f"outside-scope untracked flag already differs: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(serialized, encoding="utf-8")


def collect_backfill(
    root: Path, receipt: dict[str, Any], arena: dict[str, Any], completion: dict[str, Any],
    receipt_path: Path, arena_path: Path, kind: str, original_experiment_id: str | None,
) -> None:
    if not supported_backfill_pairing(arena):
        write_outside_scope_flag(root, receipt, arena)
        return
    experiment_id = backfill_id(receipt)
    record_path = root / "records" / f"{experiment_id}.json"
    if not record_path.exists():
        run_record_tool_with_json(("write", "--root", str(root), "--record"), backfill_record(
            receipt, arena, completion, kind, original_experiment_id,
        ))
        run_record_tool(
            "complete-arena", "--root", str(root), "--experiment-id", experiment_id,
            "--arena", str(arena_path), "--recorded-at", completion["recorded_at"],
            "--arena-started-at", completion["arena_started_at"],
            "--pipeline-ended-at", completion["pipeline_ended_at"],
            "--raw-artifact-reference", completion["merged_artifact"]["url"],
        )
    record = read_record(root, experiment_id)
    if record.get("backfill", {}).get("source_run") != {
        "workflow_name": "AI Arena", "id": receipt["source_run_id"], "attempt": receipt["source_run_attempt"],
    }:
        raise CollectionError("existing Backfill does not match the lifecycle receipt source run")
    write_immutable_manifest(
        root / "evidence" / f"{experiment_id}.json",
        evidence_manifest(record, receipt_path, arena_path, completion),
    )


def collect(root: Path, receipt_path: Path, arena_path: Path, completion_path: Path) -> None:
    receipt = load_json(receipt_path)
    run_record_tool("validate-arena-receipt", "--receipt", str(receipt_path))
    completion = validate_completion_metadata(load_json(completion_path), receipt)
    arena = load_json(arena_path)
    experiment = receipt.get("experiment")
    if not isinstance(experiment, dict):
        raise CollectionError("lifecycle receipt.experiment must be an object")
    if experiment.get("tracking_state") == "untracked":
        collect_backfill(root, receipt, arena, completion, receipt_path, arena_path, "untracked", None)
        return
    if experiment.get("tracking_state") != "planned":
        raise CollectionError("lifecycle receipt must be planned or untracked")
    experiment_id = require_string(experiment.get("experiment_id"), "lifecycle receipt.experiment.experiment_id")
    record = read_record(root, experiment_id)

    if record.get("status") == "in_progress":
        run_record_tool(
            "validate-arena-receipt", "--root", str(root), "--experiment-id", experiment_id,
            "--receipt", str(receipt_path),
        )
        try:
            run_record_tool(
                "validate-arena-completion", "--root", str(root), "--experiment-id", experiment_id,
                "--arena", str(arena_path),
            )
        except RecordToolError as error:
            if error.returncode != 2:
                raise
            invalidate_reason = (
                "Observed AI Arena evidence contradicts frozen conditions "
                f"({error}); source artifact: {completion['merged_artifact']['url']}."
            )
            run_record_tool(
                "invalidate", "--root", str(root), "--experiment-id", experiment_id,
                "--reason", invalidate_reason,
            )
            if supported_backfill_pairing(arena):
                linkage_summary = (
                    f"Contradictory source artifact {completion['merged_artifact']['url']} is retained "
                    f"in retrospective Backfill {backfill_id(receipt)}."
                )
            else:
                linkage_summary = (
                    f"Contradictory source artifact {completion['merged_artifact']['url']} is flagged outside "
                    "the initial Backfill pairing scope; no Backfill was created."
                )
            amendment = {
                "amendment_id": f"amd-backfill-run-{receipt['source_run_id']}-attempt-{receipt['source_run_attempt']}",
                "amended_at": completion["recorded_at"],
                "kind": "evidence_linkage",
                "summary": linkage_summary,
            }
            run_record_tool_with_json(
                ("amend", "--root", str(root), "--experiment-id", experiment_id, "--amendment"), amendment
            )
            collect_backfill(
                root, receipt, arena, completion, receipt_path, arena_path,
                "frozen_conditions_contradiction", experiment_id,
            )
            return
        run_record_tool(
            "complete-arena", "--root", str(root), "--experiment-id", experiment_id,
            "--arena", str(arena_path), "--recorded-at", completion["recorded_at"],
            "--arena-started-at", completion["arena_started_at"],
            "--pipeline-ended-at", completion["pipeline_ended_at"],
            "--raw-artifact-reference", completion["merged_artifact"]["url"],
        )
        record = read_record(root, experiment_id)
    elif record.get("status") == "invalidated":
        collect_backfill(
            root, receipt, arena, completion, receipt_path, arena_path,
            "frozen_conditions_contradiction", experiment_id,
        )
        return
    elif record.get("status") != "completed":
        raise CollectionError("only an in-progress planned Experiment can be collected")

    binding = record.get("run_binding")
    expected_binding = {
        "workflow_name": "AI Arena",
        "source_run_id": receipt["source_run_id"],
        "source_run_attempt": receipt["source_run_attempt"],
        "commit_sha": receipt["commit_sha"],
    }
    if binding != expected_binding:
        raise CollectionError("persisted run binding does not match the lifecycle receipt")
    write_immutable_manifest(
        root / "evidence" / f"{experiment_id}.json",
        evidence_manifest(record, receipt_path, arena_path, completion),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--arena", required=True, type=Path)
    parser.add_argument("--completion", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        collect(args.root, args.receipt, args.arena, args.completion)
    except CollectionError as error:
        print(f"AI Arena completion collection failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
