"""R03 whole-model comparison on synthetic fixtures only."""
from proposal_dry_run import planned, validate
from spatial_encoding import CHANNELS


def arm_settings():
    linear = dict(optimizer="full_batch_sgd", learning_rate=.25, initialization="zeros",
                  objective="conditional_cross_entropy")
    return dict(
        A=dict(linear, format="tactical_orders_v1", parameters=19),
        B=dict(linear, format="tactical_enhanced_v1", parameters=49,
               groups=dict(distances=True, coverage=True, timing=True)),
        C0=dict(format="tactical_hex_v1", parameters=30780, attention=True,
                channels=list(CHANNELS), neighbors=6, initialization="seeded",
                optimizer="full_batch_sgd", learning_rate=.1,
                objective="selected_team_conditional_cross_entropy"))


def r03_plan():
    arms = arm_settings()
    return planned("R03", hypothesis="Observable geometry and mechanics can improve tactical orders over A and B.",
                   change="Compare C0 separately with A and B as whole models. No component attribution.",
                   representation=dict(arms["C0"], family="C0", weight_parent=None),
                   controls=dict(issue=252, arms=arms, comparisons=["C0 vs A", "C0 vs B"],
                                 diagnostics="tactical_pairs", reply="rest", dtype="float64"))
