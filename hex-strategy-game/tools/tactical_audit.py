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
    for bundle, folder in pairs:
        pair = verify_pair(bundle, folder, plan_path, godot, log,
                           checkpoint=checkpoint, remaining_seconds=remaining_seconds)
        verified.append(pair)
        sources.append(dict(pair["training_export"], **summarize_decisions(pair["rows"])))
    report = summarize_decisions(row for pair in verified for row in pair["rows"])
    return Audit(dict(report, sources=sources), verified)


def decision_id(row):
    """Stable identity for one supervised example, independent of its provenance."""
    proposal = row["labels"]["proposal"]
    if proposal is None:
        return None
    selected = proposal["plans"][proposal["selected_rank"]]["actions"]
    return digest([row["state"], row["inputs"], selected])


def summarize_decisions(rows):
    """Count decisions only. This projection does not establish eligibility."""
    labels = {}
    supervised = fallback = 0
    for row in rows:
        decision = decision_id(row)
        if decision is None:
            fallback += 1
            continue
        supervised += 1
        context = digest([row["state"], row["inputs"]])
        labels.setdefault(context, set()).add(decision)
    conflicts = [dict(context=context, decisions=sorted(choices))
                 for context, choices in sorted(labels.items()) if len(choices) > 1]
    return dict(supervised=supervised, fallback=fallback, conflicts=conflicts,
                distinct=sum(map(len, labels.values())))
