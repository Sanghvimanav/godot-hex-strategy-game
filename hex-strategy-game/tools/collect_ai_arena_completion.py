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
from pathlib import Path
from typing import Any


RECORD_TOOL = Path(__file__).with_name("experiment_records.py")


class CollectionError(ValueError):
    """Raised when a completed workflow cannot be safely consolidated."""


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
        raise CollectionError(message)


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


def collect(root: Path, receipt_path: Path, arena_path: Path, completion_path: Path) -> None:
    receipt = load_json(receipt_path)
    experiment = receipt.get("experiment")
    if not isinstance(experiment, dict) or experiment.get("tracking_state") != "planned":
        raise CollectionError("untracked AI Arena completions are handled by the Backfill lifecycle")
    experiment_id = require_string(experiment.get("experiment_id"), "lifecycle receipt.experiment.experiment_id")
    completion = validate_completion_metadata(load_json(completion_path), receipt)
    record = read_record(root, experiment_id)

    if record.get("status") == "in_progress":
        run_record_tool(
            "validate-arena-receipt", "--root", str(root), "--experiment-id", experiment_id,
            "--receipt", str(receipt_path),
        )
        run_record_tool(
            "validate-arena-completion", "--root", str(root), "--experiment-id", experiment_id,
            "--arena", str(arena_path),
        )
        run_record_tool(
            "complete-arena", "--root", str(root), "--experiment-id", experiment_id,
            "--arena", str(arena_path), "--recorded-at", completion["recorded_at"],
            "--arena-started-at", completion["arena_started_at"],
            "--pipeline-ended-at", completion["pipeline_ended_at"],
            "--raw-artifact-reference", completion["merged_artifact"]["url"],
        )
        record = read_record(root, experiment_id)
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
