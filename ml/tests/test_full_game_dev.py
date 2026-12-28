import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game" / "tools"))
import full_game_dev as dev


class DevelopmentPairTest(unittest.TestCase):
    def setUp(self):
        self.config = dev.plan(1, 2, "selective")
        self.opening = dict(seed=1, family="extraction", initial_state={"z": 1, "a": 2})
        first = dict(turn=1, state_before=self.opening["initial_state"], state_after={"t": 1},
                     terran_actions=[], zerg_actions=[], decision_times_ms=dict(terran=3, zerg=8.5),
                     observation_sha256=dict(terran="a"*64, zerg="b"*64),
                     alive_after=dict(terran=1, zerg=1),
                     command_hex_capture_completed=dict(terran=False, zerg=False))
        last = dict(first, turn=2, state_before=first["state_after"], state_after={"t": 2})
        win = dict(challenger_group="terran", champion_group="zerg", winner="terran",
                   status="terminal", termination_reason="elimination", turns_played=1,
                   history=[dict(first, alive_after=dict(terran=1, zerg=0))])
        cap = dict(challenger_group="zerg", champion_group="terran", winner="",
                   status="turn_limit", termination_reason="turn_limit", turns_played=2,
                   history=[first, last])
        self.pair = dict(self.opening, **self.config, games=[win, cap])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "pair"
        self.outputs = dict(identity=dev.IDENTITY, inspect=self.opening, pair=self.pair,
                            audit=dict(verified=True))
        self.calls = []
        revision = patch.object(dev, "clean_revision", return_value="a" * 40)
        self.revision = revision.start()
        self.addCleanup(revision.stop)
        runner = patch.object(subprocess, "run", side_effect=self.godot)
        runner.start()
        self.addCleanup(runner.stop)

    def godot(self, command, *, stdout, stderr, check, timeout):
        self.assertTrue(check)
        request = json.loads(Path(command[-2].removeprefix("--request=")).read_bytes())
        output = Path(command[-1].removeprefix("--output="))
        mode = request.pop("mode")
        self.calls.append((mode, timeout))
        expected = dict(identity={}, inspect=dict(seed=1), pair=self.config,
                        audit=dict(self.config, record=self.pair))
        self.assertEqual(request, expected[mode])
        output.write_text(json.dumps(self.outputs[mode]))

    def play(self):
        return dev.run(self.folder, "godot", 20, self.config)

    def audit(self):
        with tempfile.TemporaryDirectory() as work:
            return dev.execute(Path(work), "godot", 20, archive=self.folder)

    def test_mirrored_pair_and_read_only_replay(self):
        report = self.play()
        self.assertEqual([g["outcome"] for g in report["games"]], ["win", "unresolved"])
        start = hashlib.sha256(b'{"a": 2, "z": 1}').hexdigest()
        self.assertTrue(all(g["start_sha256"] == start for g in report["games"]))
        self.assertEqual(report["timing"]["challenger"]["p50_ms"], 8.5)
        self.assertEqual(report["timing"]["champion"]["p50_ms"], 3)
        self.assertEqual(self.audit(), report)
        self.assertEqual([m for m, _ in self.calls],
                         ["identity", "inspect", "pair", "audit", "identity", "inspect", "audit"])
        with self.assertRaises(FileExistsError):
            self.play()

    def test_sentinel_is_an_explicit_challenger(self):
        self.config = dev.plan(1, 2, "vanguard_sentinel")
        self.pair.update(self.config)
        self.assertEqual(self.play()["config"]["challenger"], "vanguard_sentinel")
        self.assertEqual(self.audit()["config"]["champion"], "balanced")

    def test_reject_invalid_plans(self):
        for args in [(True, 2, "balanced"), (65, 2, "selective"), (1, 0, "retain"),
                     (1, 101, "balanced"), (1, 2, "unknown")]:
            with self.assertRaises(ValueError):
                dev.plan(*args)

    def test_pair_failures(self):
        for change in [
            lambda p, g, t: p.update(seed=2),
            lambda p, g, t: p.update(family="production"),
            lambda p, g, t: p.update(max_turns=3),
            lambda p, g, t: p.update(challenger="balanced"),
            lambda p, g, t: p["games"].pop(),
            lambda p, g, t: g.update(challenger_group="terran"),
            lambda p, g, t: g.update(winner="zerg"),
            lambda p, g, t: g.update(turns_played=1, history=[t]),
            lambda p, g, t: t.update(state_before={"x": 0}),
            lambda p, g, t: t.update(state_after={"x": 1}),
            lambda p, g, t: t.update(terran_actions=None),
            lambda p, g, t: t.update(alive_after=dict(terran=0, zerg=0)),
            lambda p, g, t: t["command_hex_capture_completed"].update(zerg=True),
            lambda p, g, t: t["observation_sha256"].pop("terran"),
            lambda p, g, t: t["decision_times_ms"].pop("zerg"),
            lambda p, g, t: t["decision_times_ms"].update(zerg=True),
            lambda p, g, t: t["decision_times_ms"].update(zerg=-1),
            lambda p, g, t: t["decision_times_ms"].update(zerg=float("nan")),
        ]:
            pair = copy.deepcopy(self.pair)
            game = pair["games"][1]
            change(pair, game, game["history"][0])
            with self.subTest(line=change.__code__.co_firstlineno), self.assertRaises(ValueError):
                dev.summarize(self.config, self.opening, pair)

    def test_installed_identity_checked_before_opening(self):
        self.outputs["identity"] = dict(dev.IDENTITY, benchmark="decisive_full_game")
        with self.assertRaisesRegex(ValueError, "suite"):
            self.play()
        self.assertEqual(len(self.calls), 1)

    def test_timeout_preserves_partial_evidence(self):
        with patch.object(dev.time, "monotonic", side_effect=[0, 1, 13, 21]):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.play()
        self.assertEqual(self.calls, [("identity", 19), ("inspect", 7)])
        self.assertTrue((self.folder / "inspect.json").exists())
        self.assertFalse((self.folder / "report.json").exists())
        self.assertEqual(json.loads((self.folder / "stop.json").read_bytes())["reason"], "seconds_cap")

    def test_reject_failed_engine_replay(self):
        self.outputs["audit"] = dict(verified=False)
        with self.assertRaisesRegex(ValueError, "replay"):
            self.play()
        self.assertFalse((self.folder / "report.json").exists())

    def test_reject_revision_change(self):
        self.revision.side_effect = ["a" * 40, "b" * 40]
        with self.assertRaisesRegex(ValueError, "revision"):
            self.play()

    def test_archived_opening_mismatch(self):
        self.play()
        (self.folder / "inspect.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "archive"):
            self.audit()

    def test_archive_tampering(self):
        self.play()
        self.pair["games"][0]["history"][0]["terran_actions"] = [{"changed": True}]
        (self.folder / "pair.json").write_text(json.dumps(self.pair))
        with self.assertRaisesRegex(ValueError, "archive"):
            self.audit()
