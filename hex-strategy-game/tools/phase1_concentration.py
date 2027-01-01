"""Offline diagnostic for already deduplicated phase1_generation.compare pool values."""
from collections import Counter

from tactical_audit import decision_id


def summarize_concentration(rows):
    """Count retained decisions per game across perspectives, without inferring exposure."""
    counts = Counter()
    seen = set()
    for row in rows:
        key = decision_id(row)
        if key is None or key != row.get("row_id") or key in seen:
            raise ValueError("expected unique matching supervised decision IDs")
        seen.add(key)
        source = row.get("source")
        if (not isinstance(source, dict)
                or source.get("arm") not in ("reference", "explore")
                or type(source.get("seed")) is not int
                or type(source.get("turn")) is not int or source["turn"] < 1
                or source.get("perspective_group") not in ("terran", "zerg")):
            raise ValueError("expected complete pooled decision provenance")
        counts[source["arm"], source["seed"]] += 1
    return dict(largest=max(counts.values(), default=0), total=sum(counts.values()))
