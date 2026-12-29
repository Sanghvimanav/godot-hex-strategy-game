"""Read-only V2.1 self-play audit on the frozen exporter checkout."""
from dataclasses import dataclass

from full_game_dev import digest
from tactical_training import verify_pair


@dataclass
class Audit:
    report: dict
    pairs: list  # Complete private verified histories, including stage-zero rows.


def audit_generation(pairs, plan_path, godot, log, *, checkpoint=None, remaining_seconds=30):
    """Reconstruct the registered pairs. remaining_seconds applies per replay."""
    verified = []
    sources = []
    decisions = set()
    supervised = fallback = 0
    for bundle, folder in pairs:
        pair = verify_pair(bundle, folder, plan_path, godot, log,
                           checkpoint=checkpoint, remaining_seconds=remaining_seconds)
        verified.append(pair)
        sources.append(pair["training_export"])
        for row in pair["rows"]:
            proposal = row["labels"]["proposal"]
            if proposal is None:
                fallback += 1
                continue
            supervised += 1
            selected = proposal["plans"][proposal["selected_rank"]]["actions"]
            decisions.add(digest([row["state"], row["inputs"], selected]))
    return Audit(dict(sources=sources, supervised=supervised, fallback=fallback,
                      distinct=len(decisions)), verified)
