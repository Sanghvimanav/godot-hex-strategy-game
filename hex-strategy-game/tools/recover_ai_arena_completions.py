#!/usr/bin/env python3
"""Recover incomplete planned AI Arena measurements from downloaded workflow facts.

The recovery adapter scans only persisted, bound in-progress Experiment records.
It never starts or retries an Arena Workflow; it either reuses the normal completion
collector when its evidence is now available, or closes an irrecoverably incomplete
record through the public Experiment-record command.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from collect_ai_arena_completion import CollectionError, collect, load_json, run_record_tool


EVIDENCE_RETENTION = timedelta(days=14)


class RecoveryError(ValueError):
    """Raised when recovery inputs cannot safely identify a bound Workflow attempt."""


def parse_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise RecoveryError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise RecoveryError(f"{field} must be an ISO-8601 timestamp") from error
    if parsed.tzinfo is None:
        raise RecoveryError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def source_runs_by_binding(path: Path) -> dict[tuple[int, int], dict[str, Any]]:
    source = load_json(path)
    runs = source.get("workflow_runs")
    if not isinstance(runs, list):
        raise RecoveryError("source runs must contain a workflow_runs array")
    indexed: dict[tuple[int, int], dict[str, Any]] = {}
    for run in runs:
        if not isinstance(run, dict):
            raise RecoveryError("workflow_runs entries must be objects")
        run_id = run.get("source_run_id")
        attempt = run.get("source_run_attempt")
        if not isinstance(run_id, int) or isinstance(run_id, bool) or run_id < 1:
            raise RecoveryError("workflow run source_run_id must be a positive integer")
        if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt < 1:
            raise RecoveryError("workflow run source_run_attempt must be a positive integer")
        key = (run_id, attempt)
        if key in indexed:
            raise RecoveryError(f"duplicate workflow run metadata for {run_id} attempt {attempt}")
        indexed[key] = run
    return indexed


def in_progress_planned_records(root: Path) -> list[dict[str, Any]]:
    records_directory = root / "records"
    if not records_directory.exists():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(records_directory.glob("*.json")):
        record = load_json(path)
        binding = record.get("run_binding")
        if record.get("status") != "in_progress" or not isinstance(binding, dict):
            continue
        if binding.get("workflow_name") != "AI Arena":
            continue
        records.append(record)
    return records


def matching_source_run(record: dict[str, Any], source_runs: dict[tuple[int, int], dict[str, Any]]) -> dict[str, Any] | None:
    binding = record["run_binding"]
    key = (binding["source_run_id"], binding["source_run_attempt"])
    run = source_runs.get(key)
    if run is None:
        return None
    for field in ("workflow_name", "event_name", "commit_sha"):
        if field == "workflow_name":
            expected = "AI Arena"
        elif field == "event_name":
            expected = "workflow_dispatch"
        else:
            expected = binding["commit_sha"]
        if run.get(field) != expected:
            raise RecoveryError(
                f"recovery metadata for {record['experiment_id']} does not match its persisted {field}"
            )
    return run


def evidence_expired(run: dict[str, Any], now: datetime) -> bool:
    ended_at = parse_timestamp(run.get("pipeline_ended_at"), "workflow run pipeline_ended_at")
    return now > ended_at + EVIDENCE_RETENTION


def invalidate(root: Path, record: dict[str, Any], reason: str) -> None:
    run_record_tool("invalidate", "--root", str(root), "--experiment-id", record["experiment_id"], "--reason", reason)


def recover(root: Path, source_runs_path: Path, artifacts_root: Path, now: datetime) -> None:
    source_runs = source_runs_by_binding(source_runs_path)
    for record in in_progress_planned_records(root):
        run = matching_source_run(record, source_runs)
        if run is None:
            continue
        conclusion = run.get("conclusion")
        if conclusion is None:
            continue
        run_artifacts = artifacts_root / str(run["source_run_id"])
        receipt = run_artifacts / "receipt.json"
        arena = run_artifacts / "manifest.json"
        has_measured_evidence = receipt.exists() and arena.exists()
        if conclusion != "success" and not has_measured_evidence:
            invalidate(
                root,
                record,
                f"AI Arena Workflow attempt {run['source_run_id']} concluded {conclusion!r} with no measured Arena evidence; it is irrecoverably incomplete and retry is not supported.",
            )
            continue
        if not has_measured_evidence:
            if evidence_expired(run, now):
                invalidate(
                    root,
                    record,
                    f"AI Arena evidence unavailable after the 14-day source-evidence retention window for Workflow attempt {run['source_run_id']}.",
                )
            continue

        completion = run_artifacts / "completion.json"
        completion.write_text(json.dumps(run), encoding="utf-8")
        try:
            collect(root, receipt, arena, completion)
        except CollectionError as error:
            raise RecoveryError(f"could not recover {record['experiment_id']}: {error}") from error

    for key in sorted(source_runs):
        run = source_runs[key]
        if run.get("conclusion") not in {"success", "failure"}:
            continue
        run_artifacts = artifacts_root / str(run["source_run_id"])
        receipt = run_artifacts / "receipt.json"
        arena = run_artifacts / "manifest.json"
        if not receipt.exists() or not arena.exists():
            continue
        receipt_value = load_json(receipt)
        experiment = receipt_value.get("experiment")
        if not isinstance(experiment, dict) or experiment.get("tracking_state") != "untracked":
            continue
        completion = run_artifacts / "completion.json"
        completion.write_text(json.dumps(run), encoding="utf-8")
        try:
            collect(root, receipt, arena, completion)
        except CollectionError as error:
            raise RecoveryError(
                f"could not recover untracked AI Arena run {run['source_run_id']}: {error}"
            ) from error


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--source-runs", required=True, type=Path)
    parser.add_argument("--artifacts-root", required=True, type=Path)
    parser.add_argument("--now", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        recover(args.root, args.source_runs, args.artifacts_root, parse_timestamp(args.now, "--now"))
    except (CollectionError, RecoveryError) as error:
        print(f"AI Arena completion recovery failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
