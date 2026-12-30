"""Bind supplied game pairs to the checkpoint of a settled generation."""
import hashlib
import json
from pathlib import Path
import re

from economy_transfer import SIDES
from full_game_dev import digest

# The only pre-versioned generation with a frozen replay index and explicit winners.
LEGACY_REVISION = "7d71a5dc56f49f1bc9e2dc2779438f6bbde81c9b"
PROJECT = Path(__file__).resolve().parents[1]


def _sha(path):
    return hashlib.sha256((PROJECT / path).read_bytes()).hexdigest()


class Generation:
    """Pass the original corpus bytes and independent receipt and frozen commit pins."""
    def __init__(self, corpus, receipt, frozen):
        """After the private reader verifies the controller record and both launches."""
        index = json.loads(corpus)
        revision = frozen["rules_version"]
        pairs = index["pairs"]
        if (frozen["suite"] != "phase2_generation" or frozen["code_revision"] != "git:"+revision
                or receipt["failed"] is not False or receipt["games"] != 2*len(pairs)
                or [p["seed"] for p in pairs] != frozen["seeds"]
                or [p["seed"] for p in pairs if p["split"] == "held"] != frozen["holdout"]):
            raise ValueError("generation does not match frozen plan")
        if (hashlib.sha256(corpus).hexdigest() != receipt["checkpoint"]
                or not re.fullmatch("[0-9a-f]{40}", revision)):
            raise ValueError("invalid generation receipt")
        self._corpus = corpus
        self.revision = revision

    def require(self, train, held):
        records = [dict(seed=t["request"]["seed"], split=name, trace_sha256=digest(t))
                   for name, games in (("train", train), ("held", held)) for t, _ in games]
        if json.loads(self._corpus) != dict(format="phase2_reference_pairs", revision=self.revision, pairs=records):
            raise ValueError("games differ from replay-verified generation")

    def require_terminal(self, trace, seed):
        score(trace, SIDES[0])
        history = trace["history"]
        final = history[-1].get("after")
        if not isinstance(final, str) or not re.fullmatch("[0-9a-f]{64}", final):
            raise ValueError("missing final state reference")
        if self.revision == LEGACY_REVISION:
            if "format" in trace:
                raise ValueError("unexpected version on archived trace")
            return
        if (trace.get("format") != "tactical_generation_v2"
                or trace.get("game_id") != f"reference:{seed}"
                or type(trace.get("turns")) is not int or trace["turns"] != len(history)
                or trace.get("final_sha256") != final
                or trace.get("generator_sha256") != _sha("tools/phase1_generation.gd")
                or trace.get("rules_sha256") != _sha("src/simulation/pure_state_command_hex_rules.gd")):
            raise ValueError("invalid terminal record or source revision")


def score(trace, side):
    reason = trace.get("termination")
    outcome = trace.get("outcome")
    if not isinstance(outcome, dict):
        raise ValueError("missing outcome")
    winner = outcome.get("winner")
    draw = winner == "" and reason != "turn_limit"
    if (side not in SIDES or outcome.get("termination_reason") != reason
            or outcome.get("draw") is not draw or winner not in (*SIDES, "")
            or reason not in ("elimination", "command_hex_capture", "simultaneous_command_hex_capture", "turn_limit")
            or (reason == "command_hex_capture" and not winner)
            or (reason in ("simultaneous_command_hex_capture", "turn_limit") and winner)):
        raise ValueError("missing or inconsistent final result")
    if reason == "turn_limit":
        return None
    return .5 if draw else float(winner == side)
