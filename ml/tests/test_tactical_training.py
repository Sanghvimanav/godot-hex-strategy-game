"""Synthetic fixtures only. No measured games or training."""
import hashlib
import json
import subprocess
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from ml.tests.test_experiment_records import REPO_ROOT, arena_planned_record

PROJECT = REPO_ROOT / "hex-strategy-game"
sys.path.insert(0, str(PROJECT / "tools"))


def synthetic_pair(folder, godot, seed=10001, *, search=False, after_rest=False):
    from tactical_openings import opening
    start = folder / "opening.json"
    start.write_text(json.dumps(opening(seed)))
    path = folder / "play.json"
    mode = "after_rest" if after_rest else "search" if search else "rest"
    subprocess.run([godot, "--headless", "--log-file", folder / "fixture.log", "--path", PROJECT,
                    "res://tests/tactical_rest_pair.tscn", "--", start, path, mode], check=True, timeout=30)
    return synthetic_plan(folder, seed)


def synthetic_plan(folder, seed):
    path = folder / "play.json"
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
    record = arena_planned_record()
    record["frozen_conditions"].update(code_revision="git:" + revision, rules_version=revision,
                                       fixture_or_seed_source="validation")
    record["frozen_conditions"]["challenger"]["model_or_checkpoint"] = "fresh"
    record["pipeline"]["training_source_ids"] = ["generation-1"]
    record["data_sources"] = [
        dict(source_id="validation", role="unfamiliar_evaluation"),
        dict(source_id="generation-1", role="self_play_training"),
    ]
    registry = dict(datasets=[
        dict(source_id="validation", pool="validation", seeds=[20001]),
        dict(source_id="generation-1", pool="development", training=True, seeds=[seed],
             trace_sha256=[hashlib.sha256(path.read_bytes()).hexdigest()]),
    ])
    plan = folder / "plan.json"
    plan.write_text(json.dumps(dict(record=record, registry=registry, source_id="generation-1", ancestry=[])))
    return plan


class SourceTest(unittest.TestCase):
    def test_self_play_generation_and_verification_reject_uncommitted_inputs(self):
        from tactical_training import SelfPlayPairs
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
        suite = SelfPlayPairs()
        # A private empty Git index makes tracked files appear uncommitted.
        with patch.dict(os.environ, GIT_INDEX_FILE=str(folder / "index")):
            with self.assertRaisesRegex(ValueError, "tracked changes"):
                suite.play_pair(folder, None, revision, 10001, 10, None)
            with self.assertRaisesRegex(ValueError, "tracked changes"):
                suite.replay_saved(folder, None, revision, 10, None)

    def test_only_registered_training_pair_bytes_can_supply_inputs(self):
        from tactical_training import export_pair
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "play.json"
        path.write_text('{"seed":10001}')
        plan = synthetic_plan(folder, 10001)
        original = plan.read_bytes()
        for change in ("unregistered", "diagnostic", "overlap", "duplicate", "validation",
                       "missing_parent", "wrong_validation_family"):
            with self.subTest(change=change):
                data = json.loads(original)
                validation, training = data["registry"]["datasets"]
                if change == "unregistered":
                    training["trace_sha256"] = ["0" * 64]
                elif change == "diagnostic":
                    training.update(training=False)
                elif change == "overlap":
                    validation["trace_sha256"] = training["trace_sha256"]
                elif change == "duplicate":
                    training["seeds"].append(10001)
                elif change == "validation":
                    training["seeds"].append(20002)
                elif change == "missing_parent":
                    data["record"]["frozen_conditions"]["challenger"]["model_or_checkpoint"] = "b" * 64
                else:
                    validation["seeds"] = [10002]
                plan.write_text(json.dumps(data))
                with self.assertRaisesRegex(ValueError, "trace|training|pool|parent"):
                    export_pair(folder, plan, None, None)


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after project import")
class TacticalTrainingTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.godot = os.environ["GODOT"]
        self.log = self.enterContext((self.folder / "verify.log").open("w"))

    def test_self_play_rehearses_both_factions_with_sentinel(self):
        from tactical_training import SelfPlayPairs
        suite = SelfPlayPairs()
        manifest, traces = suite.rehearse(self.folder, self.godot, 10001)
        self.assertEqual(manifest["map_profile"], "tactical_self_play_fixture")
        for role in ("champion", "challenger"):
            self.assertEqual(manifest[role + "_profile"], "vanguard_sentinel")
        for trace in traces:
            turn, = trace["history"]
            for side, work in turn["work"].items():
                proposal = turn["proposals"][side]
                self.assertEqual(proposal["version"], 1)
                self.assertGreater(len(proposal["plans"]), 1)
                chosen = proposal["plans"][proposal["selected_rank"]]
                self.assertEqual(chosen["actions"], turn[side + "_actions"])
                self.assertEqual(proposal["exploration_profile"], "greedy")
                self.assertIsNone(proposal["competitive_mixture"])
                inputs = turn["inputs"][side]
                marine = inputs["capabilities"].get("1")
                if side == "terran":
                    self.assertEqual(marine["actions"]["attack_short"]["max_range"], 1)
                used = []
                for plan in proposal["plans"]:
                    self.assertIsInstance(plan["worst_case_score"], (int, float))
                    for action in plan["actions"]:
                        self.assertIn(action, inputs["legal_actions"])
                        used.append(action)
                self.assertTrue(any(a not in used for a in inputs["legal_actions"]))
                self.assertTrue(work["effective_settings"]["vanguard_depth"])
        self.assertEqual(suite.replay_saved(self.folder, self.godot, "fixture", 30, self.log,
                                            fixture=True), (manifest, traces))

    def test_complete_pair_reproduces_pre_turn_observations_for_each_seat(self):
        plan = synthetic_pair(self.folder, self.godot)
        from tactical_training import export_pair, verify_pair
        args = self.folder, plan, self.godot, self.log
        bundle = export_pair(*args)
        self.assertEqual(verify_pair(json.loads(json.dumps(bundle)), *args), bundle)
        saved = json.loads((self.folder / "play.json").read_bytes())
        rows = bundle["rows"]
        self.assertEqual(len(rows), 240)
        self.assertEqual(len({row["source"]["game_id"] for row in rows}), 2)
        for index, row in enumerate(rows):
            side = ("terran", "zerg")[index % 2]
            turn = saved["games"][index // 120]["history"][index % 120 // 2]
            self.assertEqual(row["source"]["turn"], turn["turn"])
            self.assertEqual(row["state"], turn["views"][side])
            self.assertEqual(row["state"]["observer_group"], side)
            self.assertEqual(row["labels"]["actions"], turn[side + "_actions"])
            self.assertEqual(row["inputs"], turn["inputs"][side])
            self.assertIsNone(row["labels"]["proposal"])
            self.assertEqual(row["labels"]["status"], "turn_limit")
            self.assertNotIn("outcome", row["labels"])

    def test_registered_orders_and_outcome_cannot_replace_verified_search(self):
        from tactical_training import export_pair
        plan = synthetic_pair(self.folder, self.godot, search=True)
        rows = export_pair(self.folder, plan, self.godot, self.log)["rows"]
        searched = [row for row in rows if row["labels"]["proposal"] is not None]
        self.assertEqual([row["source"]["perspective_group"] for row in searched], ["terran", "zerg"] * 2)
        path = self.folder / "play.json"
        original = path.read_bytes()
        for change in ("absent", "illegal", "false_score", "leak"):
            with self.subTest(change=change):
                data = json.loads(original)
                first = data["games"][0]["history"][0]
                plan = first["proposals"]["terran"]["plans"][1]
                if change == "absent":
                    first["proposals"]["terran"] = None
                elif change == "illegal":
                    plan["actions"][0]["unit_id"] = 99
                elif change == "false_score":
                    plan["worst_case_score"] += 1
                else:
                    first["inputs"]["terran"]["opponent_actions"] = first["zerg_actions"]
                path.write_text(json.dumps(data))
                # Even registering those bytes cannot make an impossible turn valid.
                registered = synthetic_plan(self.folder, 10001)
                with self.assertRaisesRegex(ValueError, "replay"):
                    export_pair(self.folder, registered, self.godot, self.log)

    def test_rejects_modified_ancestry_receipt_and_private_features(self):
        from tactical_training import export_pair, verify_pair
        plan = synthetic_pair(self.folder, self.godot)
        checkpoint = self.folder / "parent"
        checkpoint.write_bytes(b"synthetic")
        parent = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
        data = json.loads(plan.read_bytes())
        data["ancestry"] = [dict(sha256=parent, parent=None, sources=["prior"])]
        record = data["record"]
        record["frozen_conditions"]["challenger"]["model_or_checkpoint"] = parent
        record["pipeline"]["training_source_ids"].append("prior")
        record["data_sources"].append(dict(source_id="prior", role="self_play_training"))
        data["registry"]["datasets"].append(
            dict(source_id="prior", pool="development", training=True, seeds=[10002]))
        plan.write_text(json.dumps(data))
        args = self.folder, plan, self.godot, self.log
        bundle = export_pair(*args, checkpoint=checkpoint)
        receipt = bundle["training_export"]
        self.assertEqual(receipt["ancestry"], data["ancestry"])
        self.assertEqual(receipt["map_profile"], "tactical_self_play_v1")
        self.assertEqual(receipt["trace_sha256"], data["registry"]["datasets"][1]["trace_sha256"][0])
        receipt["ancestry"][0]["sources"] = ["validation"]
        with self.assertRaisesRegex(ValueError, "receipt"):
            verify_pair(bundle, *args, checkpoint=checkpoint)
        receipt["ancestry"] = data["ancestry"]
        bundle["rows"][0]["state"]["opponent_actions"] = bundle["rows"][1]["labels"]["actions"]
        with self.assertRaisesRegex(ValueError, "rows"):
            verify_pair(bundle, *args, checkpoint=checkpoint)
        checkpoint.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            export_pair(*args, checkpoint=checkpoint)

    def test_rehearsals_never_qualify_even_when_registered(self):
        from tactical_training import SelfPlayPairs, export_pair
        SelfPlayPairs().rehearse(self.folder, self.godot, 10001)
        (self.folder / "rehearse.json").rename(self.folder / "play.json")
        plan = synthetic_plan(self.folder, 10001)
        with self.assertRaisesRegex(ValueError, "unexpected tactical"):
            export_pair(self.folder, plan, self.godot, self.log)
