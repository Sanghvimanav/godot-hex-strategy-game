"""One-turn CPU parity diagnostic. No training, dispatch or strength measurement."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile

from proposal_budget import Deadline
from handwritten_arena import PROJECT
from proposal_model import FORMAT, linear_score, propose
import tactical_policy
from tactical_openings import TacticalPairs

ABS_TOL = 1e-6
REL_TOL = 1e-6


def capture(godot, checkpoint, *, budget=None):
    """Use the same exposed fixture as proposal_comparison.rehearse."""
    budget = budget or Deadline(45)
    budget.remaining()
    _read_model(checkpoint)
    request = TacticalPairs()._request(20001)
    request.update(mode="rehearse", map_profile="proposal_comparison_v1", checkpoint=checkpoint)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        source, result = folder / "request.json", folder / "seats.json"
        source.write_text(json.dumps(request))
        subprocess.run([godot, "--headless", "--log-file", folder / "fixture.log",
                        "--path", PROJECT, "res://tests/proposal_parity.tscn", "--", source, result],
                       check=True, timeout=budget.remaining())
        seats = json.loads(result.read_bytes())
        budget.remaining()
        return seats


def _move(view, inputs, model, order, team):
    moving = int(bool(order["path"]))
    return [moving], moving * model["move_bonus"]


SCORERS = {FORMAT: linear_score, tactical_policy.FORMAT: tactical_policy.score, "synthetic_move_v1": _move}


def _close(left, right):
    return math.isclose(left, right, abs_tol=ABS_TOL, rel_tol=REL_TOL)


def _legal(label, orders, legal):
    units = {a["unit_id"] for a in legal}
    if (not units or len(orders) != len(units) or any(a not in legal for a in orders)
            or {a["unit_id"] for a in orders} != units):
        raise ValueError(f"{label} illegal team orders")


def _delivery(side, name, decision, legal):
    label = f"{side} {name}"
    _legal(label, decision["submitted"], legal)
    budget = 100 if name == "deadline" else 5000
    elapsed, completed = decision["elapsed_usec"], decision["completed_usec"]
    if not math.isfinite(elapsed) or elapsed <= 0:
        raise ValueError(f"{label} elapsed time")
    if not 0 < completed <= min(elapsed, budget * 1000):
        raise ValueError(f"{label} completion past deadline or submission")
    stage = decision["stage"]
    if name != "arena":
        if decision["budget_ms"] != budget or decision["early_submit"] is not (elapsed < budget * 1000):
            raise ValueError(f"{label} early submission")
        if (name == "early" and not decision["early_submit"]) or (name == "deadline" and decision["early_submit"]):
            raise ValueError(f"{label} early submission")
        if decision.get("fallback") != ("rest" if stage == 0 else ""):
            raise ValueError(f"{label} fallback")
    if name in ("arena", "local") and (stage != 2 or elapsed > budget * 1000 or decision["stop"] == "deadline"):
        raise ValueError(f"{label} incomplete search")
    if stage == 0:
        if (decision["proposal"] or decision["simulations"] or decision["root"]
                or any(a["action_key"] not in ("reload", "recharge", "rest_no_energy")
                       for a in decision["submitted"])):
            raise ValueError(f"{label} invalid fallback")
    elif stage not in (1, 2) or not 0 < decision["root"] <= decision["simulations"] or not decision["proposal"]:
        raise ValueError(f"{label} incomplete work or unreported fallback")


def _read_model(checkpoint):
    path = Path(checkpoint["path"])
    if not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError("missing or oversized checkpoint")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != checkpoint["sha256"]:
        raise ValueError("stale checkpoint digest")
    return json.loads(raw)


def verify(checkpoint, seats, *, scorers=SCORERS):
    """Check captured decisions against the pinned model and training inference."""
    model = _read_model(checkpoint)
    identity = dict(format=model["format"], input_schema=model.get("input_schema", "proposal_inputs_v1"))
    if any(checkpoint.get(key, value) != value for key, value in identity.items()):
        raise ValueError("incompatible checkpoint")
    if model["format"] not in scorers and model["format"] != "tactical_hex_v1":
        raise ValueError("missing training scorer for checkpoint")
    report = {}
    for side in ("terran", "zerg"):
        row = seats[side]
        legal = row["inputs"]["legal_actions"]
        if model["format"] == "tactical_hex_v1":
            from spatial_policy import reference
            expected = reference(checkpoint, row["view"], row["inputs"], 1)
            trace = expected["trace"]
        else:
            trace = []
            expected = propose(row["view"], row["inputs"], model, scorer=scorers[model["format"]], trace=trace)
        if len(trace) != len(row["trace"]):
            raise ValueError(f"{side} score count")
        for index, (train, cpu) in enumerate(zip(trace, row["trace"])):
            if len(train["features"]) != len(cpu["features"]) or not all(
                    map(_close, train["features"], cpu["features"])):
                raise ValueError(f"{side} features at score {index}")
            if not _close(train["score"], cpu["score"]):
                raise ValueError(f"{side} score {index}")
        for name in ("native", "arena", "local", "early", "deadline"):
            if name != "native":
                _delivery(side, name, row[name], legal)
                if row[name]["stage"] == 0:
                    continue
            proposal = row[name] if name == "native" else row[name]["proposal"]
            if (any(proposal.get(key) != value for key, value in identity.items())
                    or name != "native" and proposal.get("sha256") != checkpoint["sha256"]):
                raise ValueError(f"{side} {name} checkpoint")
            if proposal["legal_count"] != len(legal):
                raise ValueError(f"{side} {name} legal count")
            _legal(f"{side} {name}", proposal["actions"], legal)
            if not _close(proposal["score"], expected["score"]):
                raise ValueError(f"{side} {name} score")
            if proposal["actions"] != expected["actions"]:
                raise ValueError(f"{side} {name} proposal orders")
        for key in ("submitted", "simulations", "stage", "root", "stop", "poll"):
            if row["arena"][key] != row["local"][key]:
                raise ValueError(f"{side} {key}")
        report[side] = dict(**identity, sha256=checkpoint["sha256"], score=expected["score"],
                            simulations=row["local"]["simulations"], scores_checked=len(trace),
                            arena=row["arena"], local=row["local"], early=row["early"], deadline=row["deadline"])
    return report


def check(godot, checkpoint, *, scorers=SCORERS, budget=None):
    """Pass an extended SCORERS mapping for other native checkpoint formats.

    Each scorer(view, inputs, model, order, team) returns (flat numeric features,
    score). Both sweeps and final scores use the training decoder. The native
    trace is collected off the clock, separately from actual published orders.
    """
    budget = budget or Deadline(45)
    result = verify(checkpoint, capture(godot, checkpoint, budget=budget), scorers=scorers)
    budget.remaining()
    return result
