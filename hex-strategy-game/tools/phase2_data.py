"""Shared checks after the private reader verifies receipts, manifests and frozen seeds."""
from economy_transfer import CAP, SIDES
from full_game_dev import digest
from phase1_generation import _example
from phase2_outcomes import Generation
from tactical_openings import opening


def verified(train, held, reservation, *, evidence=None):
    """Return original reference games, keeping both played orders for supervision."""
    if not isinstance(evidence, Generation):
        raise ValueError("missing replay-verified generation")
    evidence.require(train, held)
    families = set()
    training_views = set()

    def check(pairs, deployment):
        traces = []
        for trace, replay in pairs:
            request = trace["request"]
            # Godot serializes JSON numbers as floats. Keep both replay records intact.
            seed = request["seed"]
            if type(seed) is float and seed.is_integer():
                seed = int(seed)
            case = opening(seed)
            initial = trace["initial"]
            family = reservation.require("training", initial)
            cells = [u["cell"] for u in case["initial"]["groups"][0]["units"]]
            if (case["family"] != deployment or family in families or initial != case["initial"]
                    or request != dict(seed=case["seed"], arm="reference", cells=cells)
                    or digest(trace) != digest(replay)):
                raise ValueError("unexpected Phase 2 opening or replay")
            families.add(family)
            history = trace["history"]
            if not 1 <= len(history) <= CAP or (trace.get("termination") == "turn_limit" and len(history) != CAP):
                raise ValueError("incomplete Phase 2 history")
            evidence.require_terminal(trace, seed)
            for turn, event in enumerate(history, 1):
                for side in SIDES:
                    item = event[side]
                    _example(item, side, turn, request)
                    if item["played"] != item["target"]:
                        raise ValueError("unexpected reference orders")
                    key = digest([item["state"], item["inputs"]])
                    if deployment == "vanguard":
                        training_views.add(key)
                    elif key in training_views:
                        raise ValueError("held observation also used for training")
            traces.append(trace)
        if not traces:
            raise ValueError("empty Phase 2 split")
        return traces

    return check(train, "vanguard"), check(held, "back_line")
