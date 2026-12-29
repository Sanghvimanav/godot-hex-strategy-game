"""R02 synthetic rehearsal. No campaign, scored games or retained models."""
import json
from pathlib import Path
import subprocess
import tempfile

from proposal_budget import Deadline
from handwritten_arena import PROJECT
from sentinel_screen import roster


# True means the legal best teams under the declared rest reply are disjoint.
EXPECTED_SWITCH = dict(movement_range=True, energy=True, defender_distance=False,
                       friendly_support=True, sighting_age=False)


def paired_probes(godot, checkpoint, *, budget=None):
    """Replay the five public pairs with the frozen Sentinel settings."""
    budget = budget or Deadline(45)
    budget.remaining()
    settings = roster()["terran"]["vanguard_sentinel"]["settings"]
    if checkpoint is not None:
        settings["proposal_checkpoint"] = {k: checkpoint[k] for k in ("path", "sha256")}
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        source, result = folder / "request.json", folder / "pairs.json"
        source.write_text(json.dumps(settings))
        subprocess.run([godot, "--headless", "--log-file", folder / "pairs.log",
                        "--path", PROJECT, "res://tools/tactical_pairs.tscn", "--", source, result],
                       check=True, timeout=budget.remaining())
        suite = json.loads(result.read_bytes())
    pairs = suite["pairs"]
    if suite["pool"] != "diagnostic" or pairs.keys() != EXPECTED_SWITCH.keys():
        raise ValueError("unexpected diagnostic fixtures")
    for fact, expected in EXPECTED_SWITCH.items():
        pair = pairs[fact]
        if pair["best_changed"] is not expected:
            raise ValueError(f"unexpected best response for {fact}")
        pair.update(expected_switch=expected, missed_response=expected and not pair["orders_changed"],
                    unnecessary_switch=not expected and pair["orders_changed"])
    budget.remaining()
    return pairs


def validate_probes(left, right):
    """Each arm must face the same legal choices and scripted reply."""
    for fact in EXPECTED_SWITCH:
        for phase in ("before", "after"):
            a, b = left[fact][phase], right[fact][phase]
            if any(a[k] != b[k] for k in ("observation", "reply", "alternatives")):
                raise ValueError(f"unmatched diagnostic controls for {fact} {phase}")


def r02_plan():
    import proposal_refit
    import tactical_policy
    from proposal_dry_run import planned

    base = list(proposal_refit.FEATURE_ORDER)
    features = base + [name for module in tactical_policy.GROUPS.values() for name in module.NAMES]
    return planned("R02", hypothesis="Tactical inputs improve responses to observable changes under fixed replies.",
                   change="Add all distance, coverage and timing inputs to refitted A.",
                   representation=dict(family="B", features=features, parameters=len(features),
                                       tactical_divisor=tactical_policy.DIVISOR,
                                       design_parent="A", weight_parent=None, optimizer="full_batch_sgd",
                                       objective="conditional_cross_entropy"),
                   controls=dict(issue=251, reference="A", reference_features=base, initialization="zeros",
                                 learning_rate=.25, updates=1, expected_switch=EXPECTED_SWITCH.copy(),
                                 diagnostic_reply="zerg rest", diagnostic_turns=1))


def rehearse_r02(record, godot, folder, corpus):
    """Fit fresh controls, pin both exports and verify both seats before diagnostics."""
    import proposal_refit
    import tactical_policy
    from proposal_dry_run import validate, validate_corpus
    from proposal_parity import capture, verify

    frozen = validate(record, r02_plan())["frozen_conditions"]
    validate_corpus(corpus, frozen)
    options = dict(seed=frozen["fit_seed"], epochs=frozen["epochs"],
                   remaining_seconds=frozen["limits"]["fit_seconds"])
    checkpoints = {arm: fit(corpus, Path(folder) / arm, **options)[-1]
                   for arm, fit in (("A", proposal_refit.fit), ("B", tactical_policy.fit))}
    models = {arm: json.loads(Path(c["path"]).read_bytes()) for arm, c in checkpoints.items()}
    shared = ("datasets", "seed", "epoch", "initialization", "optimizer", "learning_rate",
              "objective", "decoder_sweeps", "code_revision", "rules_version")
    if (any(models["A"][k] != models["B"][k] for k in shared)
            or models["A"]["feature_order"] != frozen["controls"]["reference_features"]
            or models["B"]["feature_order"] != frozen["representation"]["features"]):
        raise ValueError("unmatched R02 controls")

    seats, parity, pairs = {}, {}, {}
    for arm, checkpoint in checkpoints.items():
        budget = Deadline(frozen["limits"]["rehearsal_seconds"])
        seats[arm] = capture(godot, checkpoint, budget=budget)
        parity[arm] = verify(checkpoint, seats[arm])
        pairs[arm] = paired_probes(godot, checkpoint, budget=budget)
    for side, seat in seats["B"].items():
        if any(seat[k] != seats["A"][side][k] for k in ("view", "inputs")):
            raise ValueError("unmatched observations or legal options")
        if (seat["private_proposal"] != seat["arena"]["proposal"]
                or seat["private_orders"] != seat["arena"]["submitted"]):
            raise ValueError("private orders influenced B")

    validate_probes(pairs["A"], pairs["B"])
    validate(record, r02_plan())
    return dict(**checkpoints, corpus_sha256=corpus.sha256, datasets=models["A"]["datasets"],
                parity=parity, pairs=pairs)
