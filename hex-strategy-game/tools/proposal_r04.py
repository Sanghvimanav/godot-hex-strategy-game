"""Synthetic matched proposal-slot ablation. Never schedule measured games."""
from proposal_dry_run import planned, validate


def r04_plan():
    return planned(
        "R04", hypothesis="Enabling the proposal slot can change submitted orders and improve tactical outcomes.",
        change="Toggle only the fitted model's proposal slot on the same Sentinel observation.",
        representation=dict(family="A/B/C0", weight_parent=None, objective="imitation"),
        controls=dict(issue=253, models=["A", "B", "C0"], slots=["enabled", "disabled"],
                      replay="matched observation and recorded search stage and deadline poll",
                      diagnostics=dict(pairs=5, side="terran", reply="rest", turns=1)))


def rehearse_r04(record, godot, folder, corpus):
    frozen = validate(record, r04_plan())["frozen_conditions"]
