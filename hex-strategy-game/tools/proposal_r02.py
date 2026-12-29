"""R02 synthetic rehearsal. No campaign, scored games or retained models."""
import json
from pathlib import Path
import subprocess
import tempfile

from handwritten_arena import PROJECT
from sentinel_screen import roster


# True means the legal best teams under the declared rest reply are disjoint.
EXPECTED_SWITCH = dict(movement_range=True, energy=True, defender_distance=False,
                       friendly_support=True, sighting_age=False)


def paired_probes(godot, checkpoint):
    """Replay the five public pairs with the frozen Sentinel settings."""
    settings = roster()["terran"]["vanguard_sentinel"]["settings"]
    if checkpoint is not None:
        settings["proposal_checkpoint"] = {k: checkpoint[k] for k in ("path", "sha256")}
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        source, result = folder / "request.json", folder / "pairs.json"
        source.write_text(json.dumps(settings))
        subprocess.run([godot, "--headless", "--log-file", folder / "pairs.log",
                        "--path", PROJECT, "res://tools/tactical_pairs.tscn", "--", source, result],
                       check=True, timeout=45)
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
    return pairs
