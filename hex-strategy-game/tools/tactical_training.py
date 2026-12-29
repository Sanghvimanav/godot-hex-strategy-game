"""Search supervision of generated Sentinel self-play pairs."""
import hashlib
import json
from pathlib import Path
import tempfile

from economy_transfer import SIDES
from full_game_dev import digest
from handwritten_arena import clean_revision
from training_export import validate
from tactical_openings import TacticalPairs, reserve


class SelfPlayPairs(TacticalPairs):
    profiles = ("vanguard_sentinel", "vanguard_sentinel")
    identity = dict(TacticalPairs.identity, map_profile="tactical_self_play_v1")
    fixture_identity = dict(identity, map_profile="tactical_self_play_fixture")

    def play_pair(self, folder, godot, revision, seed, remaining_seconds, log):
        _require_revision(revision)
        result = super().play_pair(folder, godot, revision, seed, remaining_seconds, log)
        _require_revision(revision)
        return result

    def replay_saved(self, folder, godot, revision, remaining_seconds, log, *, fixture=False):
        if not fixture:
            _require_revision(revision)
        result = super().replay_saved(folder, godot, revision, remaining_seconds, log, fixture=fixture)
        if not fixture:
            _require_revision(revision)
        return result

    def _case(self, seed):
        return reserve([seed], [])[0]

    def _request(self, seed):
        self._case(seed)
        return super()._request(seed)


def _require_revision(revision):
    if clean_revision() != revision:
        raise ValueError("self-play requires the frozen revision")


def export_pair(folder, plan_path, godot, log, *, checkpoint=None, remaining_seconds=30):
    """Verify the exact bytes projected. Only state and inputs may enter inference."""
    raw_plan = Path(plan_path).read_bytes()
    plan = json.loads(raw_plan)
    raw_pair = (Path(folder) / "play.json").read_bytes()
    seed = json.loads(raw_pair)["seed"]
    receipt = validate(plan, [seed], checkpoint)
    receipt.update(plan_sha256=hashlib.sha256(raw_plan).hexdigest(),
                   trace_sha256=hashlib.sha256(raw_pair).hexdigest(), seed=seed)
    frozen = plan["record"]["frozen_conditions"]
    if not checkpoint and frozen["challenger"]["model_or_checkpoint"] != "fresh":
        raise ValueError("declare a fresh start or supply the parent checkpoint")
    sources = {item["source_id"]: item for item in plan["registry"]["datasets"]}
    current = sources[receipt["source_id"]]
    training = [seed for name in receipt["training_source_ids"] for seed in sources[name]["seeds"]]
    reserve(training, sources[frozen["fixture_or_seed_source"]]["seeds"])
    # One registered saved pair per opening, in reservation order.
    hashes = current.get("trace_sha256", [])
    if (len(hashes) != len(current["seeds"]) or len(set(hashes)) != len(hashes)
            or hashes[current["seeds"].index(seed)] != receipt["trace_sha256"]):
        raise ValueError("unregistered tactical training trace")
    with tempfile.TemporaryDirectory() as tmp:
        # Replaying an immutable snapshot avoids reopening a changed source file.
        path = Path(tmp)
        (path / "play.json").write_bytes(raw_pair)
        manifest, traces = SelfPlayPairs().replay_saved(
            path, godot, receipt["rules_version"], remaining_seconds, log)
    receipt["map_profile"] = manifest["map_profile"]
    rows = []
    for game, trace in zip(manifest["games"], traces, strict=True):
        for turn in trace["history"]:
            for side in SIDES:
                rows.append(dict(
                    state=turn["views"][side],
                    inputs=turn["inputs"][side],
                    labels=dict(proposal=turn["proposals"][side],
                                actions=turn[side + "_actions"], status=game["status"],
                                winner_group=game["winner_group"], termination_reason=game["termination_reason"]),
                    source=dict(game_id=game["game_id"], turn=turn["turn"],
                                perspective_group=side, work=turn["work"][side]),
                ))
    return dict(training_export=receipt, rows=rows)


def verify_pair(bundle, folder, plan_path, godot, log, **options):
    """Reconstruct all rows from the independently retained plan and pair."""
    expected = export_pair(folder, plan_path, godot, log, **options)
    if digest(expected) != digest(bundle):
        raise ValueError("tactical receipt or rows disagree with replay")
    return expected
