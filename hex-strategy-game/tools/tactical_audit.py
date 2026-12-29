"""Read-only V2.1 self-play audit on the frozen exporter checkout."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from full_game_dev import digest
from handwritten_arena import clean_revision
from tactical_training import verify_pair


@dataclass
class Audit:
    report: dict
    pairs: list  # Complete private verified histories, including stage-zero rows.


def audit_generation(pairs, plan_path, godot, log, *, checkpoint=None, remaining_seconds=30):
    """Reconstruct every registered pair, allowing remaining_seconds per replay.

    Supply (bundle, folder) tuples as for proposal_model.train, in any order.
    For the original fresh-start pilot, put the clean frozen checkout's tools
    first on PYTHONPATH so its verifier and Godot project supply the replay.
    Keep both report and pairs private. Only the report omits raw histories.
    """
    raw = Path(plan_path).read_bytes()
    plan = json.loads(raw)
    plan_digest = hashlib.sha256(raw).hexdigest()
    dataset, = (d for d in plan["registry"]["datasets"] if d["source_id"] == plan["source_id"])
    ordered = sorted(pairs, key=lambda item: item[0]["training_export"]["seed"])
    seeds = [bundle["training_export"]["seed"] for bundle, _ in ordered]
    if not seeds or seeds != sorted(dataset["seeds"]) or len(set(seeds)) != len(seeds):
        raise ValueError("require every registered pair exactly once")
    # The original fresh-start exporter predates the clean-checkout guard.
    revision = clean_revision()
    if checkpoint:
        from proposal_model import verify_parent
        record = plan["record"]
        parent = record["frozen_conditions"]["challenger"]["model_or_checkpoint"]
        training = record["pipeline"]["training_source_ids"]
        datasets = {d["source_id"]: d for d in plan["registry"]["datasets"]
                    if d["source_id"] in training}
        verify_parent(checkpoint, parent, datasets, plan["source_id"], plan["ancestry"])
    verified = []
    sources = []
    for bundle, folder in ordered:
        pair = verify_pair(bundle, folder, plan_path, godot, log,
                           checkpoint=checkpoint, remaining_seconds=remaining_seconds)
        if pair["training_export"]["plan_sha256"] != plan_digest:
            raise ValueError("generation plan changed during replay")
        verified.append(pair)
        sources.append(dict(pair["training_export"], **summarize_decisions(pair["rows"])))
    if clean_revision() != revision:
        raise ValueError("frozen exporter revision changed")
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
