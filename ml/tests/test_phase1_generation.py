"""Short public rehearsal. No measured or private inputs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[2] / "hex-strategy-game"
sys.path.insert(0, str(PROJECT / "tools"))
from spatial_observation import project


@unittest.skipUnless(os.getenv("GODOT"), "needs imported Godot project")
class GenerationTest(unittest.TestCase):
    def test_narrow_keeps_observation_memory_with_four_simulations_or_fewer(self):
        with tempfile.TemporaryDirectory() as d:
            request = Path(d) / "request.json"
            request.write_text(json.dumps(dict(arm="narrow", fixture=True)))
            out = Path(d) / "play"
            subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT, "--log-file", Path(d) / "fixture.log",
                            "res://tools/phase1_generation.tscn", "--", request, out], timeout=20, check=True)
            turn, = json.loads(out.read_text())["history"]
            for side in ("terran", "zerg"):
                self.assertIn("tracks", turn[side]["state"])
                self.assertLessEqual(turn[side]["simulations"], 4)

    def test_rehearsal_reconstructs_observations_legal_targets_and_board(self):
        with tempfile.TemporaryDirectory() as d:
            request = Path(d) / "request.json"
            request.write_text(json.dumps(dict(arm="explore", fixture=True)))
            traces = []
            for name in ("play", "replay"):
                out = Path(d) / name
                subprocess.run([os.environ["GODOT"], "--headless", "--path", PROJECT, "--log-file", Path(d) / "fixture.log",
                                "res://tools/phase1_generation.tscn", "--", request, out],
                               timeout=20, check=True)
                traces.append(json.loads(out.read_text()))
            self.assertEqual(*traces)
            self.assertEqual(traces[0]["outcome"], dict(winner="", draw=False, termination_reason="turn_limit"))
            self.assertEqual(len(traces[0]["history"]), 1)
            turn, = traces[0]["history"]
            self.assertEqual(traces[0]["format"], "tactical_generation_v2")
            self.assertEqual(traces[0]["game_id"], "explore:1")
            self.assertIs(type(traces[0]["turns"]), int)
            self.assertEqual(traces[0]["turns"], 1)
            self.assertEqual(traces[0]["final_sha256"], turn["after"])
            for field, source in [("generator_sha256", "tools/phase1_generation.gd"),
                                  ("rules_sha256", "src/simulation/pure_state_command_hex_rules.gd")]:
                self.assertEqual(traces[0][field], hashlib.sha256((PROJECT / source).read_bytes()).hexdigest())
            for side in ("terran", "zerg"):
                row = turn[side]
                project(row["state"], row["inputs"], 1)
                self.assertEqual(row["state"]["observer_group"], side)
                self.assertEqual(len(row["target"]), 3)
                for order in row["target"] + row["played"]:
                    self.assertIn(order, row["inputs"]["legal_actions"])


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        from tactical_openings import opening
        from tactical_reservations import reserve_openings
        pools = {name: [opening(seed)["initial"]] for name, seed in
                 zip(("training", "development", "diagnostic", "selection", "v22"),
                     (10201, 20011, 20012, 20013, 20014))}
        self.reservation = reserve_openings(pools, dict(rehearsal=[], calibration=[], comparison=[], reserved=[]))

    def test_all_starts_must_be_reserved_for_training_before_first_dispatch(self):
        from phase1_generation import compare
        with self.assertRaisesRegex(ValueError, "outside reserved"):
            compare([10201, 10203], self.reservation, self.fail)

    def test_discordant_replay_yields_no_examples(self):
        from phase1_generation import compare
        from tactical_openings import opening

        def run(request, replay):
            return dict(initial=opening(10201)["initial"], request=request, history=[dict(after=str(replay))])

        with self.assertRaisesRegex(ValueError, "replay"):
            compare([10201], self.reservation, run)

    def test_only_new_post_divergence_decisions_count_and_common_targets_are_compared(self):
        from phase1_generation import compare
        from tactical_openings import opening

        def seat(side, turn, key):
            unit = dict(unit_id=1, cell=[0, 0])
            state = dict(groups=[dict(name=side, units=[unit])], last_seen={}, observer_group=side,
                         turn_number=turn, hex_radius=1, command_hexes={})
            legal = [dict(unit_id=1, action_key=k, path=[], end_point=[0, 0]) for k in ("A", "B")]
            cap = dict(actions={k: dict(key=k) for k in ("A", "B")}, sight_range=1)
            inputs = dict(legal_actions=legal, capabilities={"1": cap})
            return dict(state=state, inputs=inputs, target=[legal[key]], played=[legal[key]], simulations=1)

        def run(request, replay):
            history = []
            for t in (1, 2):
                row = {s: seat(s, t, int(request["arm"] == "narrow" and s == "terran"))
                       for s in ("terran", "zerg")}
                if request["arm"] == "explore" and t == 1:
                    row["terran"]["played"] = [row["terran"]["inputs"]["legal_actions"][1]]
                history.append(dict(row, after=request["arm"]))
            return dict(initial=opening(10201)["initial"], request=request, history=history, termination="elimination")

        report, examples = compare([10201], self.reservation, run)
        self.assertEqual(report["explore"]["distinct"], 2)
        self.assertEqual(report["explore"]["additional"], 0)
        self.assertEqual(report["narrow"]["matched_targets"], 2)
        self.assertEqual(report["narrow"]["common_positions"], 4)
        self.assertEqual(len(examples), 4)

        def full_only(request, replay):
            self.assertNotEqual(request["arm"], "narrow")
            return run(request, replay)

        full, snapshot = compare([10201], self.reservation, full_only, include_narrow=False)
        self.assertEqual(set(full), {"reference", "explore"})
        self.assertEqual(snapshot, examples)
