"""Monotone S01 revisions. A saved hold can request stricter tests, never a pass."""
import json
from science_protocol import digest, encode
from learning_plan import unique_fields

LIMIT = 3
# The only pre-loop proposal eligible for migration. Neither file can be replaced.
ORIGINAL = "2d22f2ef59697dd20c3a276e5d3206bda7f5a243135ee3e7e18e51265eb48f58"
VERDICT = "899786a39d6ddebf805fb91a24f22467c585fd79175253594c9f17e30afbe224"
CONTROLS = {
    "isolation": ["encoded board separation and conflicting label rejection"],
    "targets": ["completed, decisive common-reply comparisons against the parent",
                "require strict worst-case advantage, excluding average-only advantages"],
    "utility": ["require four unique search disagreements per faction per opening",
                "zero regressions on previously correct held joint plans"],
}


def read(path):
    if path.is_symlink():
        raise ValueError("linked evidence")
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def step(plan, verdict, checks, previous):
    if (set(verdict) != {"sha256", "decision", "reason", "checks"}
            or verdict["sha256"] != digest(encode(plan)) or verdict["decision"] != "hold"
            or not isinstance(verdict["reason"], str) or not verdict["reason"].strip()
            or set(verdict["checks"]) != set(checks)
            or any(type(v) is not bool for v in verdict["checks"].values())):
        raise ValueError("invalid hold")
    failed = sorted(k for k, passed in verdict["checks"].items() if not passed)
    if not failed or any(k not in CONTROLS or previous.get(k, 0) >= len(CONTROLS[k]) for k in failed):
        return None
    return previous | {k: previous.get(k, 0) + 1 for k in failed}


def bind(plan, levels, predecessor):
    protocol = plan["records"][0]["frozen_conditions"]["protocol"]
    protocol["rework"] = dict(previous=predecessor, levels=levels,
                              requirements=[rule for k in sorted(levels)
                                            for rule in CONTROLS[k][:levels[k]]])
    if levels.get("utility"):
        protocol["min_disagreements"] = 4
    protocol["guard"] = (f"Require {protocol['min_disagreements']} unique decisive disagreements "
                         "per side on every opening and 16 train rows")
    return plan


def pending(folder):
    if (not (folder / "enabled").is_file() or (folder / "frozen.json").exists()
            or (folder / "child-receipt.json").exists() or (folder / "game").exists()):
        return False
    return (not (folder / "revision-1").exists()
            and digest((folder / "proposal.json").read_bytes()) == ORIGINAL
            and digest((folder / "verdict.json").read_bytes()) == VERDICT)


def verify_chain(chain):
    for folder, plan, review in chain:
        if (folder.is_symlink() or encode(read(folder / "proposal.json")) != encode(plan)
                or encode(read(folder / "verdict.json")) != encode(review)):
            raise ValueError("changed scientific history")
