"""R03 whole-model comparison on synthetic fixtures only."""
import json
from pathlib import Path
import time

from full_game_dev import digest
from proposal_dry_run import planned, validate, validate_corpus
from proposal_r02 import EXPECTED_SWITCH, paired_probes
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
                                 diagnostics="tactical_pairs", expected_switch=EXPECTED_SWITCH.copy(),
                                 reply="zerg rest", dtype="float64", limits_per_arm=True))


def fit_arms(frozen, folder, corpus, *, costs=None):
    """Use only replay-verified synthetic pairs, one fresh fit per architecture."""
    import proposal_refit
    import spatial_policy
    import tactical_policy

    validate_corpus(corpus, frozen)
    settings = arm_settings()
    manifest = corpus.manifest
    if (frozen["controls"]["arms"] != settings or frozen["phase"] != "synthetic"
            or any(s["map_profile"] != "tactical_self_play_v1" for s in manifest["sources"])):
        raise ValueError("expected synthetic fixtures and fixed arms")

    options = dict(seed=frozen["fit_seed"], epochs=frozen["epochs"],
                   remaining_seconds=frozen["limits"]["fit_seconds"])
    descriptors = {}
    for name, spec in settings.items():
        dest = Path(folder) / name
        start = time.monotonic()
        if name == "C0":
            result = spatial_policy.fit(corpus, dest, attention=True, **options)
        elif name == "B":
            result = tactical_policy.fit(corpus, dest, **spec["groups"], **options)[-1]
        else:
            result = proposal_refit.fit(corpus, dest, **options)[-1]
        elapsed = time.monotonic() - start
        if elapsed > frozen["limits"]["fit_seconds"]:
            raise TimeoutError("synthetic fit exceeded budget")
        if costs is not None:
            costs[name] = elapsed
        model = json.loads(Path(result["path"]).read_bytes())
        actual = dict(model)
        if name != "C0":
            actual.update(parameters=model["parameter_count"], **model["settings"])
            actual["train_ids_sha256"] = model["datasets"][model["source_id"]]["ordered_rows_sha256"]
        expected = dict(corpus_sha256=corpus.sha256, train_ids_sha256=digest(manifest["splits"]["train"]),
                        epoch=options["epochs"], seed=options["seed"], parent=None,
                        rules_version=frozen["rules_version"], dtype="float64")
        for key in ("format", "parameters", "attention", "groups", "optimizer", "learning_rate", "objective"):
            if key in spec:
                expected[key] = spec[key]
        if any(actual.get(k) != value for k, value in expected.items()):
            raise ValueError(f"{name} checkpoint disagrees with matched settings")
        descriptors[name] = {k: result[k] for k in ("path", "sha256")}
    return descriptors


def rehearse_r03(record, godot, folder, corpus):
    from proposal_parity import capture, verify

    frozen = validate(record, r03_plan())["frozen_conditions"]
    costs = {}
    checkpoints = fit_arms(frozen, folder, corpus, costs=costs)
    arms = {}
    for name, checkpoint in checkpoints.items():
        start = time.monotonic()
        seats = capture(godot, checkpoint)
        parity = verify(checkpoint, seats)
        for side, result in parity.items():
            seat = seats[side]
            result.update(inference_usec=seat["inference_usec"], inputs_sha256=digest([seat["view"], seat["inputs"]]))
            if name == "C0" and (seat["private_proposal"] != result["arena"]["proposal"]
                                 or seat["private_orders"] != result["arena"]["submitted"]):
                raise ValueError("private orders changed C0")
        arms[name] = dict(fit_seconds=costs[name], parity=parity, probes=paired_probes(godot, checkpoint))
        if time.monotonic() - start > frozen["limits"]["rehearsal_seconds"]:
            raise TimeoutError("R03 rehearsal exceeded budget")

    def team(actions):
        return sorted(actions, key=lambda action: action["unit_id"])

    matched, diagnostics = {}, {}
    for baseline in ("A", "B"):
        comparison = matched[f"C0 vs {baseline}"] = {}
        for side, c0 in arms["C0"]["parity"].items():
            other = arms[baseline]["parity"][side]
            if c0["inputs_sha256"] != other["inputs_sha256"]:
                raise ValueError("unmatched observations or legal options")
            left, right = c0["arena"], other["arena"]
            comparison[side] = dict(orders_changed=team(left["submitted"]) != team(right["submitted"]),
                                    proposal_changed=team(left["proposal"]["actions"]) != team(right["proposal"]["actions"]))
        probes = diagnostics[f"C0 vs {baseline}"] = {}
        for fact, expected in frozen["controls"]["expected_switch"].items():
            pairs = {arm: arms[arm]["probes"][fact] for arm in ("C0", baseline)}
            for phase in ("before", "after"):
                a, b = (pair[phase] for pair in pairs.values())
                if any(a[key] != b[key] for key in ("observation", "reply", "alternatives")):
                    raise ValueError("unmatched diagnostic positions or replies")
            probes[fact] = dict(expected_switch=expected, responses={
                arm: dict(switched=pair["orders_changed"], before=pair["before"]["verdict"],
                          after=pair["after"]["verdict"]) for arm, pair in pairs.items()})
    validate(record, r03_plan())
    return dict(corpus_sha256=corpus.sha256, arms=arms, matched=matched, diagnostics=diagnostics,
                match_score=None, uncertainty=None)
