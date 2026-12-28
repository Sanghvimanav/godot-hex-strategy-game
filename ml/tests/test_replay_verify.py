"""Private-data-free checks through scripts/ai replay."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "hex-strategy-game"


@unittest.skipUnless(os.getenv("GODOT"), "requires Godot integration")
class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.inputs = cls.folder / "inputs"
        cls.inputs.mkdir()
        result = subprocess.run(
            [os.environ["GODOT"], "--headless", "--quit-after", "5", "--path", str(PROJECT),
             "res://tests/replay_fixture.tscn", "--", str(cls.inputs)],
            env=dict(os.environ, HOME=temp.name, XDG_DATA_HOME=temp.name),
            capture_output=True, text=True, timeout=30)
        if result.returncode or "SCRIPT ERROR" in result.stderr:
            raise AssertionError(result.stdout + result.stderr)

    def replay(self, *args, success=False):
        result = subprocess.run([ROOT / "scripts/ai", "replay", *args],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return json.loads(result.stdout)["matches"]

    def test_different_legal_order_on_matching_board(self):
        match, = self.replay("verify", self.inputs / "changed/trace.json")
        self.assertEqual(match["state"], "pass")
        self.assertEqual(match["observation"], "pass")
        self.assertEqual(match["orders"], "fail")
        self.assertEqual(match["first"], {"turn": 1, "seat": "zerg", "reason": "orders"})

    def test_exact_with_separate_work(self):
        match, = self.replay("verify", self.inputs / "current/trace.json", success=True)
        for field in ("state", "orders", "observation", "budget"):
            self.assertEqual(match[field], "pass")
        self.assertGreater(match["root"], 0)
        self.assertEqual(match["refinement"], 0)

    def rewrite(self, source="current"):
        trace = json.loads((self.inputs / source / "trace.json").read_text())
        path = self.folder / "modified.json"
        return trace, path

    def test_unsupported_revision_and_missing_time(self):
        trace, path = self.rewrite()
        trace["source"]["policy_revision"] = "unknown"
        del trace["turns"][0]["ai_diagnostics"]["elapsed_ms"]
        path.write_text(json.dumps(trace))
        match, = self.replay("verify", path)
        self.assertEqual(match["orders"], "unverifiable")
        self.assertEqual(match["budget"], "unverifiable")
        self.assertEqual(match["state"], "pass")
        self.assertIn("revision", match["reasons"])
        self.assertIn("timing_or_work", match["reasons"])

    def test_match_only_result_and_pre_turn_visibility(self):
        match, = self.replay("verify", self.inputs / "legacy/trace.json")
        self.assertEqual(match["state"], "pass")
        self.assertEqual(match["orders"], "unverifiable")
        self.assertEqual(match["observation"], "pass")
        self.assertEqual(match["confirmed_losses"], 1)
        trace, path = self.rewrite("legacy")
        trace["winner"] = "zerg"
        path.write_text(json.dumps(trace))
        match, = self.replay("verify", path)
        self.assertEqual(match["state"], "fail")

    def test_discovery_is_explicit_and_counts_all_matches(self):
        matches = self.replay("verify", "--all", "--root", self.inputs)
        self.assertEqual([m["match"] for m in matches], [1, 2, 3])
        self.assertEqual([m["orders"] for m in matches], ["fail", "pass", "unverifiable"])
        empty = self.folder / "empty"
        empty.mkdir(exist_ok=True)
        self.assertEqual(self.replay("verify", "--all", "--root", empty), [])

    def test_challenger_stops_before_dead_humans_order(self):
        match, = self.replay("compare", self.folder / "compare/trace.json",
                             "--challenger", "balanced", success=True)
        self.assertEqual(match["state"], "pass")
        self.assertEqual(match["comparison"], {"diverged": 1, "status": "incompatible", "turn": 2})

    def test_preview_rest_delivery_timing(self):
        trace, path = self.rewrite()
        turn = trace["turns"][0]
        self.assertEqual(turn["ai_actions"][0]["action_key"], "reload")
        trace["source"].update(ai_variant="selective_preview", ai_agent_profile="balanced", budget_ms=500)
        turn.update(ai_variant="selective_preview", ai_policy="", ai_evaluator="", ai_diagnostics={},
                    completed_stage=0, fallback="rest", budget_ms=500, early_submit=True,
                    completed_usec=100, elapsed_usec=200)
        turn["ai_settings"].update(own_max_plans=4, opponent_max_plans=4, selective_depth=True)
        path.write_text(json.dumps(trace))
        match, = self.replay("verify", path, success=True)
        self.assertEqual(match["root"], 0)
        turn["completed_usec"] = 500001
        path.write_text(json.dumps(trace))
        match, = self.replay("verify", path)
        self.assertEqual(match["budget"], "fail")

    def test_truncated_recording_and_hidden_feedback(self):
        trace, path = self.rewrite()
        trace["turns_played"] = 2
        trace["turns"][0]["ai_observation"]["confirmed"] = [999]
        path.write_text(json.dumps(trace))
        match, = self.replay("verify", path)
        self.assertEqual(match["state"], "fail")
        self.assertEqual(match["observation"], "fail")
        self.assertEqual(match["first"], {"turn": 1, "seat": "zerg", "reason": "observation_or_feedback"})

    def test_zero_exit_is_not_a_receipt(self):
        worker = self.folder / "fake-godot-worker"
        for output in ("", "SCRIPT ERROR: broken", 'REPLAY {"first":{}}'):
            worker.write_text("#!/bin/sh\nif [ \"$1\" = --version ]; then echo 4.6.0; "
                              f"else echo '{output}'; fi\n")
            worker.chmod(0o700)
            result = subprocess.run(
                [ROOT / "scripts/ai", "replay", "verify", self.inputs / "current/trace.json"],
                capture_output=True, text=True, env=dict(os.environ, GODOT=str(worker)))
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)

    def test_invalid_input_does_not_hide_other_matches(self):
        root = self.folder / "mixed"
        root.mkdir()
        (root / "trace.json").write_text("null")
        (root / "current").mkdir()
        (root / "current/trace.json").write_bytes((self.inputs / "current/trace.json").read_bytes())
        good, bad = self.replay("verify", "--all", "--root", root)
        self.assertEqual(good["state"], "pass")
        self.assertEqual(bad["state"], "unverifiable")
