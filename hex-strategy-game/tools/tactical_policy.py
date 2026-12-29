"""B. Linear imitation with independently selectable observed tactical features."""
import time

import proposal_model
import proposal_refit
import spatial_coverage
import spatial_distances
import spatial_timing

FORMAT = "tactical_enhanced_v1"
GROUPS = {"distances": spatial_distances, "coverage": spatial_coverage, "timing": spatial_timing}
DIVISOR = 4


def _encode(view, inputs, order, team, flags):
    values = proposal_model.features(view, inputs, order, team)
    for name, module in GROUPS.items():
        if flags[name]:
            values.extend(x / DIVISOR for x in module.features(view, inputs, order, team))
    return values


def fit(corpus, output_dir, *, seed, distances=True, coverage=True, timing=True,
        epochs=3, limit=None, resume=None, remaining_seconds=30):
    flags = dict(distances=distances, coverage=coverage, timing=timing)
    if any(type(v) is not bool for v in flags.values()) or not any(flags.values()):
        raise ValueError("enable at least one tactical feature group")
    order = list(proposal_refit.FEATURE_ORDER)
    for name, module in GROUPS.items():
        if flags[name]:
            order.extend(module.NAMES)
    feature_seconds = 0.

    def encode(view, inputs, action, team):
        nonlocal feature_seconds
        start = time.perf_counter()
        values = _encode(view, inputs, action, team, flags)
        feature_seconds += time.perf_counter() - start
        return values

    reports = proposal_refit.fit(
        corpus, output_dir, seed=seed, epochs=epochs, limit=limit, resume=resume,
        remaining_seconds=remaining_seconds, format_id=FORMAT, feature_order=order, encode=encode,
        settings=dict(groups=flags, tactical_divisor=DIVISOR))
    return [dict(report, feature_seconds=feature_seconds) for report in reports]


def score(view, inputs, model, order, team):
    values = _encode(view, inputs, order, team, model["settings"]["groups"])
    return values, sum(x*w for x, w in zip(values, model["weights"], strict=True))
