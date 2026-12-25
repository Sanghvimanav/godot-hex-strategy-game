"""Verify two runs of the frozen Balanced benchmark pair."""
import argparse
import json
from pathlib import Path

REFERENCE = Path(__file__).resolve().parents[2] / "docs/ai/original-opponent.json"


def without_timing(fields):
    # json's object_hook visits nested search telemetry too.
    return {key: value for key, value in fields.items() if not key.endswith("elapsed_ms")}


def check(path, expected):
    manifest = json.loads(path.read_text(), object_hook=without_timing)
    if manifest.get("rules_version") != expected["rules_version"]:
        raise SystemExit(f"{path}: incompatible rules, do not pool")
    if manifest != expected:
        changed = sorted(key for key in manifest.keys() | expected.keys()
                         if manifest.get(key) != expected.get(key))
        raise SystemExit(f"{path}: original opponent mismatch in {', '.join(changed)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", nargs=2, type=Path)
    first, second = parser.parse_args().manifests
    if first.samefile(second):
        raise SystemExit("supply two distinct runs")
    reference = json.loads(REFERENCE.read_text())
    for path in (first, second):
        check(path, reference)
    print("Both mirrored pairs match the original benchmark opponent.")
