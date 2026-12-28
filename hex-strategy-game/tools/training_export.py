"""Read-only preflight for the two Godot training exporters."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from experiment_records import check_pools


def validate(plan, seeds, checkpoint):
    record = plan["record"]
    registry = plan["registry"]
    training_seeds = check_pools(record, registry, "selection")
    if record["status"] not in {"planned", "in_progress"}:
        raise ValueError("use a planned or active Experiment record")
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent, text=True,
    ).strip()
    frozen = record["frozen_conditions"]
    if frozen["code_revision"] != "git:" + revision or frozen["rules_version"] != revision:
        raise ValueError("code revision and rules version must match the exporter checkout")
    source = plan["source_id"]
    if checkpoint and source == "diverse-variations":
        raise ValueError("neural openings require a separate training source")
    training = set(record["pipeline"]["training_source_ids"])
    if source not in training or any(
        item["role"] != "self_play_training"
        for item in record["data_sources"] if item["source_id"] in training
    ):
        raise ValueError("only declared self-play sources are eligible")
    if not seeds or any(type(seed) is not int or seed <= 0 for seed in seeds):
        raise ValueError("explicit positive training seeds required")
    if not set(seeds) <= training_seeds[source]:
        raise ValueError("unregistered training opening")
    ancestry = plan["ancestry"]
    if not isinstance(ancestry, list) or bool(ancestry) != bool(checkpoint):
        raise ValueError("explicit ancestry required for a neural checkpoint")
    expected = None
    if checkpoint:
        with Path(checkpoint).open("rb") as stream:
            expected = hashlib.file_digest(stream, "sha256").hexdigest()
        if record["frozen_conditions"]["challenger"]["model_or_checkpoint"] != expected:
            raise ValueError("checkpoint differs from frozen conditions")
    seen = set()
    inherited = set()
    for node in ancestry:
        digest = node["sha256"]
        if digest != expected or digest in seen or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("broken checkpoint chain")
        seen.add(digest)
        if not isinstance(node["sources"], list) or not node["sources"]:
            raise ValueError("missing checkpoint sources")
        inherited.update(node["sources"])
        expected = node["parent"]
    if expected is not None or inherited != training - {source}:
        raise ValueError("incomplete or overlapping checkpoint ancestry")
    return {
        "contract_version": 1,
        "ancestry": ancestry,
        "experiment_id": record["experiment_id"],
        "source_id": source,
        "rules_version": revision,
        "code_revision": "git:" + revision,
        "training_source_ids": sorted(training),
    }


if __name__ == "__main__":
    try:
        plan = Path(sys.argv[1]).read_bytes()
        result = validate(json.loads(plan), json.loads(sys.argv[2]), sys.argv[3])
        result["plan_sha256"] = hashlib.sha256(plan).hexdigest()
        print(json.dumps(result))
    except (ValueError, TypeError, KeyError, OSError, IndexError, subprocess.CalledProcessError) as error:
        sys.exit(f"Training preflight failed: {error}")
