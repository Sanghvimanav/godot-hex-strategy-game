"""Public synthetic fixtures only. No sealed registry, owner evidence or dispatch."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

try:
    from ml.tests.test_full_game_gate import sample, gate
except ModuleNotFoundError:
    from test_full_game_gate import sample, gate
import ai_cli
import confirmation
import economy_transfer as transfer
import sentinel_screen


class PublicExecutableTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).absolute()
        self.override = self.root / "Godot 4.6.app/Contents/MacOS/CustomEngine"
        self.override.parent.mkdir(parents=True)
        self.fallback = self.root / "bin/godot"
        self.fallback.parent.mkdir()
        for binary in (self.override, self.fallback):
            binary.touch(mode=0o755)
        self.suite = transfer.TransferSuite()
        self.pair = dict(seed=102, suite=self.suite.public, cap=1, roster=sentinel_screen.roster()["terran"],
                         initial=transfer._initial(102), family=transfer.FAMILIES[102 % 3], games=[])

    def worker(self, command, **kwargs):
        mode = json.loads(Path(command[-2]).read_text())["mode"]
        self.assertIn(mode, ("rehearse", "recheck"))
        # Stop at the recheck process boundary before evidence processing.
        if mode == "recheck":
            return subprocess.CompletedProcess(command, 1, stdout="")
        Path(command[-1]).write_text(json.dumps(self.pair))
        return subprocess.CompletedProcess(command, 0, stdout="")

    def test_public_workers_use_doctor_executable(self):
        for override, search in ((self.override, self.root), (self.override, self.fallback.parent),
                                 (None, self.fallback.parent)):
            with self.subTest(override=override, search=search), tempfile.TemporaryDirectory() as temp, \
                    patch.dict(os.environ, PATH=str(search)), \
                    patch("subprocess.check_output", return_value="4.6.stable") as version, \
                    patch("subprocess.run", side_effect=self.worker) as run:
                if override is None:
                    os.environ.pop("GODOT", None)
                else:
                    os.environ["GODOT"] = str(override)
                expected = ai_cli.godot()
                self.assertEqual(expected, str(override or self.fallback))
                version.reset_mock()
                with self.assertRaisesRegex(ValueError, "invalid economy transfer recheck"):
                    self.suite.rehearse(Path(temp))
                with self.assertRaisesRegex(ValueError, "invalid economy transfer recheck"):
                    self.suite.replay_saved(Path(temp), public=True)
                self.assertEqual([call.args[0] for call in version.call_args_list],
                                 [[expected, "--version"]] * 2)
                self.assertEqual([(call.args[0][0], Path(call.args[0][-1]).name) for call in run.call_args_list],
                                 [(expected, "rehearse.json"), (expected, "recheck.json"),
                                  (expected, "recheck.json")])

    def test_invalid_override_never_launches_public_children(self):
        (self.root / "rehearse.json").write_text(json.dumps(self.pair))
        with patch.dict(os.environ, GODOT=str(self.root / "missing"), PATH=str(self.fallback.parent)), \
                patch("subprocess.check_output") as version, patch("subprocess.run", side_effect=self.worker) as run:
            with self.assertRaisesRegex(ValueError, "GODOT"):
                self.suite.rehearse(self.root)
            with self.assertRaisesRegex(ValueError, "GODOT"):
                self.suite.replay_saved(self.root, public=True)
            version.assert_not_called()
            run.assert_not_called()


class TransferTest(unittest.TestCase):
    def test_freeze_requires_exact_screened_settings_and_new_approval(self):
        record, registry, games, checks = sample(openings=6)
        plan = record["frozen_conditions"]["plan"]
        plan["challenger"] = dict(name="vanguard_sentinel", own=4, replies=4)
        with patch("platform.system", return_value="Darwin"), patch("platform.platform", return_value="Mac"), \
                patch("subprocess.check_output", side_effect=["Apple M4", "4.6.stable.official.89cea1439"]):
            frozen = confirmation.local_conditions(plan, "a"*40, "synthetic")
        record["frozen_conditions"] = frozen
        expected = sentinel_screen.roster()["terran"]["vanguard_sentinel"]
        self.assertEqual(json.loads(frozen["challenger"]["configuration"]), expected)
        record["promotion_gate"]["gate_version"] = "full-game-v2"

        def check(version):
            digest = gate.conditions_digest(record)
            checks.update(conditions_sha256=digest)
            for row in games:
                row.update(conditions_sha256=digest)
            return gate.review(record, registry, games, checks, approved_version=version,
                               approved_conditions_sha256=digest)["verdict"]

        self.assertEqual(check("full-game-v2"), "pass")
        self.assertEqual(check("full-game-v1"), "blocked")
        expected["settings"]["hidden_home"] = False
        frozen["challenger"]["configuration"] = json.dumps(expected, sort_keys=True)
        self.assertEqual(check("full-game-v2"), "blocked")

    def test_read_only_admission_and_interrupted_evidence(self):
        try:
            from ml.tests.test_confirmation import ConfirmationTest
        except ModuleNotFoundError:
            from test_confirmation import ConfirmationTest
        fixture = ConfirmationTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        args = (fixture.root, fixture.registry, fixture.record["frozen_conditions"], fixture.owner["claim_id"])
        with self.assertRaises(ValueError):
            confirmation.check_claim(*args)
        confirmation.preflight(fixture.record, fixture.registry, owner=fixture.owner,
                               screen=fixture.screen, suite=fixture.suite, audit=lambda rows: fixture.checks)
        self.assertEqual(list(fixture.root.iterdir()), [])
        play = fixture.suite.play

        def interrupted(*params):
            if params[1].name == "1":
                raise ValueError("interrupted")
            return play(*params)

        fixture.suite.play = interrupted
        with self.assertRaisesRegex(ValueError, "interrupted"):
            fixture.run_once()
        partial = fixture.root / fixture.owner["conditions_sha256"] / "partial.json"
        self.assertEqual(len(json.loads(partial.read_text())["games"]), 2)
        with self.assertRaisesRegex(ValueError, "consumed"):
            confirmation.check_claim(*args)

    @unittest.skipUnless(os.getenv("GODOT"), "set GODOT for synthetic pair")
    def test_installed_suite_and_public_rehearsal(self):
        import economy_transfer as transfer
        with patch.dict(os.environ, PATH=str(Path(os.environ["GODOT"]).parent) + os.pathsep + os.environ["PATH"]):
            adapter = transfer.TransferSuite()
            self.assertEqual(adapter.inspect(), dict(benchmark="decisive_full_game", arena_suite_version=1,
                                                     map_profile="economy_transfer_v1"))
            with tempfile.TemporaryDirectory() as temp:
                manifest, traces = adapter.rehearse(Path(temp))
                self.assertEqual(manifest["map_profile"], "public_rehearsal")
                self.assertEqual([game["challenger_group"] for game in manifest["games"]], ["terran", "zerg"])
                self.assertEqual(manifest["counts"], {"unresolved": 2})
                self.assertEqual([len(trace["history"]) for trace in traces], [1, 1])
                start = traces[0]["history"][0]["state_before"]
                self.assertEqual(start, traces[1]["history"][0]["state_before"])
                self.assertEqual([group["resources"]["people"] for group in start["groups"]], [3, 3])
                self.assertEqual(len(start["tile_resources"]), 7)
                for game, trace in zip(manifest["games"], traces):
                    for side in gate.FACTIONS:
                        self.assertGreater(trace["decision_times_ms"][0][side], 0)
                        self.assertLessEqual(trace["decision_times_ms"][0][side], 5000)
                        self.assertGreater(trace["history"][0][side + "_search_simulations"], 0)

    @unittest.skipUnless(os.getenv("GODOT"), "set GODOT for synthetic pair")
    def test_multi_turn_replay_rejects_modified_submission_and_late_seat(self):
        import economy_transfer as transfer
        with tempfile.TemporaryDirectory() as temp, patch.dict(
                os.environ, PATH=str(Path(os.environ["GODOT"]).parent) + os.pathsep + os.environ["PATH"]):
            folder = Path(temp)
            adapter = transfer.TransferSuite()
            manifest, traces = adapter.rehearse(folder, multi_turn=True)
            self.assertEqual([len(trace["history"]) for trace in traces], [3, 3])
            self.assertEqual(adapter.replay_saved(folder, public=True), (manifest, traces))
            path = folder / "rehearse.json"
            saved = path.read_bytes()
            for game, trace in zip(manifest["games"], traces):
                work = trace["history"][0]["work"]
                for role in ("champion", "challenger"):
                    seat = work[game[role + "_group"]]
                    self.assertEqual(seat["effective_settings"], manifest[role + "_settings"])
                    self.assertFalse(seat["interrupted"])
            # Replay a synthetic legal narrow publication without a timing race.
            narrow = json.loads(saved)
            row = narrow["games"][1]["history"][1]
            seat = row["work"]["terran"]
            seat.update(completed_stage=1, interrupted=True, root_simulations=4, simulations=4)
            row["terran_search_simulations"] = 4
            seat["effective_settings"].update(own_max_plans=2, opponent_max_plans=2)
            path.write_text(json.dumps(narrow))
            adapter.replay_saved(folder, public=True)
            for key, value in (("interrupted", False), ("effective_settings", manifest["champion_settings"])):
                wrong = json.loads(json.dumps(narrow))
                wrong["games"][1]["history"][1]["work"]["terran"][key] = value
                path.write_text(json.dumps(wrong))
                with self.assertRaises(ValueError):
                    adapter.replay_saved(folder, public=True)
            for field in ["orders", "timing"]:
                packet = json.loads(saved)
                turn = packet["games"][1]["history"][1]
                if field == "orders":
                    turn["zerg_actions"] = []
                else:
                    turn["decision_times_ms"]["terran"] = 5001
                path.write_text(json.dumps(packet))
                with self.assertRaises(ValueError):
                    adapter.replay_saved(folder, public=True)

    def test_public_starts_cannot_qualify_and_synthetic_suite_cannot_claim(self):
        try:
            from ml.tests.test_confirmation import ConfirmationTest
        except ModuleNotFoundError:
            from test_confirmation import ConfirmationTest
        fixture = ConfirmationTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        record, registry, _, _ = sample(openings=6)
        plan = record["frozen_conditions"]["plan"]
        plan["challenger"] = dict(name="vanguard_sentinel", own=4, replies=4)
        record["frozen_conditions"] = confirmation.local_conditions(plan, "a"*40, "synthetic")
        record["promotion_gate"]["gate_version"] = "full-game-v2"
        screen = dict(fixture.screen, challenger=plan["challenger"])
        owner = dict(fixture.owner, version="full-game-v2", reviewed_screen=screen,
                     conditions_sha256=gate.conditions_digest(record))
        with self.assertRaisesRegex(ValueError, "suite"):
            confirmation.preflight(record, registry, owner=owner, screen=screen, audit=lambda rows: {},
                                   suite=fixture.suite)
        plan["seeds"][:] = range(101, 107)
        registry["datasets"][0]["seeds"] = list(plan["seeds"])
        with self.assertRaisesRegex(ValueError, "public"):
            gate.preflight(record, registry, approved_version="full-game-v2",
                           approved_conditions_sha256=gate.conditions_digest(record))
