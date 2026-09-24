#!/usr/bin/env python3
"""Write the bounded historical neural-versus-Handwritten Arena Backfill.

The source deliberately contains normalized claims and source references rather
than archived Arena traces. It uses the Experiment-record command-line boundary
to write one chronological historical record and rebuild the catalog and view.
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
DEFAULT_SOURCE = Path(__file__).with_name("historical_neural_arena_backfill.json")
RECORDS_CLI = Path(__file__).with_name("experiment_records.py")
RAW_TRACE_KEYS = {"history", "trace", "traces", "raw_trace", "raw_traces"}


class BackfillError(ValueError):
    """Raised when a historical source exceeds the Backfill's evidence boundary."""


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


def load_backfill_record(path: Path) -> dict[str, Any]:
    """Load the bounded historical source before handing it to the public CLI."""

    source = _load_json(path)
    if source.get("historical_backfill_schema_version") != BACKFILL_SCHEMA_VERSION:
        raise BackfillError(f"historical_backfill_schema_version must be {BACKFILL_SCHEMA_VERSION}")
    record = source.get("record")
    if not isinstance(record, dict):
        raise BackfillError("Backfill source must contain a record object")
    _reject_raw_traces(record)
    return record


def write_backfill(root: Path, source: Path) -> None:
    """Create the historical record through the public Experiment-record CLI."""

    record = load_backfill_record(source)
    with tempfile.TemporaryDirectory() as directory:
        record_path = Path(directory) / "historical-record.json"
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
        write_backfill(args.root, args.source)
    except BackfillError as error:
        print(f"Historical Arena Backfill failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
