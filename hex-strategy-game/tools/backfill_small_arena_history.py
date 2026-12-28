#!/usr/bin/env python3
"""Write bounded historical Small-Arena self-play Experiment Backfills.

The input retains only normalized learning-curve facts plus GitHub Actions
references and artifact digests.  It deliberately does not copy archived game
traces into Experiment records.  Each historical trial is written through the
public Experiment-record CLI so catalog and Markdown views remain canonical.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


BACKFILL_SCHEMA_VERSION = 1
DEFAULT_SOURCE = Path(__file__).with_name("historical_small_arena_backfill.json")
RECORDS_CLI = Path(__file__).with_name("experiment_records.py")
COMBINED_TRIAL_ID = "exp-historical-small-arena-v5-lr1e-3-2026-09"
SPLIT_TRIAL_IDS = {
    "exp-historical-small-arena-v5-lr1e-3-initial-2026-09",
    "exp-historical-small-arena-v5-lr1e-3-continuation-2026-09",
}
RAW_TRACE_KEYS = {"history", "trace", "traces", "raw_trace", "raw_traces"}


class BackfillError(ValueError):
    """Raised when the historical source exceeds the Backfill evidence boundary."""


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise BackfillError(f"missing Backfill source: {path}") from error
    except json.JSONDecodeError as error:
        raise BackfillError(f"invalid Backfill JSON: {error.msg}") from error
    if not isinstance(value, dict):
        raise BackfillError("Backfill source must be a JSON object")
    return value


def _reject_raw_traces(value: Any, path: str = "source") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in RAW_TRACE_KEYS:
                raise BackfillError(f"raw trace payloads are not allowed ({path}.{key})")
            _reject_raw_traces(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_raw_traces(child, f"{path}[{index}]")


def load_backfill_records(path: Path) -> list[dict[str, Any]]:
    """Load every bounded historical record before handing it to the public CLI."""

    source = _load_json(path)
    if source.get("historical_backfill_schema_version") != BACKFILL_SCHEMA_VERSION:
        raise BackfillError(f"historical_backfill_schema_version must be {BACKFILL_SCHEMA_VERSION}")
    records = source.get("records")
    if not isinstance(records, list) or not records:
        raise BackfillError("Backfill source must contain a non-empty records array")
    experiment_ids: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise BackfillError("Backfill records must be JSON objects")
        experiment_id = record.get("experiment_id")
        if not isinstance(experiment_id, str) or not experiment_id:
            raise BackfillError("Backfill records must have an experiment_id")
        if experiment_id in experiment_ids:
            raise BackfillError(f"duplicate experiment_id: {experiment_id}")
        experiment_ids.add(experiment_id)
        _reject_raw_traces(record)
    return records


def write_backfills(root: Path, source: Path) -> None:
    """Create historical records through the public Experiment-record CLI."""

    records = load_backfill_records(source)
    # The record CLI writes one trial at a time. Check for overlapping history before the first write.
    incoming = {record["experiment_id"] for record in records}
    related = incoming & (SPLIT_TRIAL_IDS | {COMBINED_TRIAL_ID})
    if related:
        trial_ids = related | {path.stem for path in (root / "records").glob("*.json")}
        if COMBINED_TRIAL_ID in trial_ids and trial_ids & SPLIT_TRIAL_IDS:
            raise BackfillError("The combined and split Small-Arena trials overlap. Use a fresh records root.")
    with tempfile.TemporaryDirectory() as directory:
        temporary_root = Path(directory)
        for index, record in enumerate(records):
            record_path = temporary_root / f"historical-record-{index}.json"
            record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(RECORDS_CLI), "write", "--root", str(root), "--record", str(record_path)],
                check=False,
                capture_output=True,
                text=True,
            )
            if completed.returncode:
                raise BackfillError(completed.stderr.strip() or "Experiment-record CLI rejected the Backfill")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        write_backfills(args.root, args.source)
    except BackfillError as error:
        print(f"Historical Small-Arena Backfill failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
