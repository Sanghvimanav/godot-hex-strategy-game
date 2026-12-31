"""Offline Phase 3 generation proposal checks. See tests/test_phase3_inputs.py.

Run python3 -B -m ml.phase3_inputs < proposal.json from the repository root.
All identifiers are opaque metadata. Validation cannot verify provenance,
grant permission, reserve resources or launch work.
"""

import json
import re
import sys


def _integer(value, minimum=1, maximum=2**63 - 1):
    return type(value) is int and minimum <= value <= maximum


def _unique_list(values, valid):
    return (isinstance(values, list) and bool(values)
            and all(valid(item) for item in values)
            and len(set(values)) == len(values))


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _disjoint_families(pools):
    if not isinstance(pools, dict) or set(pools) != {"train", "familiar", "fresh", "sealed"}:
        return False

    def identifier(value):
        return isinstance(value, str) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]*", value)

    seen = set()
    for ids in pools.values():
        if not _unique_list(ids, identifier) or not seen.isdisjoint(ids):
            return False
        seen.update(ids)
    return True


def validate_manifest(manifest: object) -> list[dict[str, str]]:
    """Return field errors for a decoded JSON proposal, or [] on success."""
    if not isinstance(manifest, dict):
        return [{"field": "manifest", "error": "expected object"}]

    errors = []

    def reject(field, reason):
        errors.append({"field": field, "error": reason})

    if not _digest(manifest.get("parent_sha256")):
        reject("parent_sha256", "expected lowercase SHA-256")
    revision = manifest.get("source_revision")
    if not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision):
        reject("source_revision", "expected full lowercase Git revision")
    elif revision == "0" * 40:
        reject("source_revision", "Git null object ID is not a revision")
    if not _unique_list(manifest.get("opponent_sha256s"), _digest):
        reject("opponent_sha256s", "expected distinct fixed opponent digests")
    if not _unique_list(manifest.get("seeds"), lambda n: _integer(n, 0)):
        reject("seeds", "expected distinct nonnegative signed 64-bit integers")
    search = manifest.get("search")
    if (not isinstance(search, dict) or set(search) != {"width", "reply_width"}
            or not all(_integer(n) for n in search.values())):
        reject("search", "expected fixed positive width and reply_width")
    if manifest.get("replay") != "verify_every_game":
        reject("replay", "must verify every game")

    allowed = {
        "parent_sha256", "source_revision", "opponent_sha256s", "search", "replay",
        "seeds", "training_source", "families", "caps", "capped_games",
    }
    if manifest.keys() - allowed:
        reject("manifest", "unexpected fields")
    if manifest.get("training_source") != "new_self_play_only":
        reject("training_source", "only new self-play on train families is permitted")
    if not _disjoint_families(manifest.get("families")):
        reject("families", "expected disjoint nonempty train, familiar, fresh and sealed IDs")

    # S01 ceilings (docs/agents/factory.md). Replays also count as games.
    caps = manifest.get("caps")
    if (not isinstance(caps, dict) or set(caps) != {"games", "worker_seconds", "spend_usd"}
            or not _integer(caps["games"], 1, 24)
            or not _integer(caps["worker_seconds"], 1, 1800)
            or not _integer(caps["spend_usd"], 0, 0)):
        reject("caps", "require 1-24 games including replays, 1-1800 worker seconds and USD 0")
    if manifest.get("capped_games") != "exclude":
        reject("capped_games", "must exclude capped games")

    return errors


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def main() -> int:
    try:
        manifest = json.loads(sys.stdin.buffer.read(), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        errors = [{"field": "manifest", "error": "expected JSON with unique keys"}]
    else:
        errors = validate_manifest(manifest)
    print(json.dumps({"errors": errors}))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
