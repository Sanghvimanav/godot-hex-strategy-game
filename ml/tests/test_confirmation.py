import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

try:
    from ml.tests.test_full_game_gate import sample, gate
except ModuleNotFoundError:
    from test_full_game_gate import sample, gate

import confirmation


class SyntheticSuite:
    def inspect(self):
        return dict(benchmark="decisive_full_game", arena_suite_version=99, map_profile="synthetic")

    def play(self, *args):
        return synthetic_pair(*args)


class ConfirmationTest(unittest.TestCase):
    def setUp(self):
        self.record, self.registry, _, self.checks = sample(("win",) * 4, openings=2)
        self.plan = self.record["frozen_conditions"]["plan"]
        for target, value in (("platform.system", "Darwin"), ("platform.platform", "macOS-arm64")):
            mock = patch(target, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        self.outputs = {"sysctl": "Apple M4", "godot": "4.6.stable.official.89cea1439"}

        def observe(cmd, **kwargs):
            if cmd[0] == "git":
                return "a" * 40 if cmd[1] == "rev-parse" else ""
            return self.outputs[cmd[0]]

        probe = patch.object(subprocess, "check_output", side_effect=observe)
        probe.start()
        self.addCleanup(probe.stop)
        self.record["frozen_conditions"] = confirmation.local_conditions(self.plan, "a"*40, "synthetic")
        self.suite = SyntheticSuite()
        self.checks["conditions_sha256"] = gate.conditions_digest(self.record)
        self.screen = dict(challenger=self.plan["challenger"], code_revision="git:" + "a"*40,
                           selection="qualified", specialist_review="cleared")
        self.owner = dict(version=gate.VERSION, claim_id="synthetic", conditions_sha256=gate.conditions_digest(self.record),
                          reviewed_screen=self.screen.copy(), suite=self.suite.inspect())
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_once(self):
        return confirmation.run(self.record, self.registry, self.root, owner=self.owner,
                                screen=self.screen, suite=self.suite, audit=lambda rows: self.checks)

    def test_no_self_approval_or_unqualified_dispatch(self):
        self.record["owner"] = self.owner
        approved = self.owner
        self.suite.inspect = lambda: self.fail("inspected runner before approval")
        for self.owner in (None, dict(approved, conditions_sha256="old"), dict(approved, version="old"), approved):
            if self.owner is approved:
                self.screen["selection"] = "no candidate"
                self.owner["reviewed_screen"] = self.screen
            with self.assertRaises(ValueError):
                self.run_once()
            self.assertEqual(list(self.root.iterdir()), [])

    def test_no_compact_or_mismatched_suite_can_claim_a_pool(self):
        approved = self.owner["suite"]
        self.suite = None
        with self.assertRaisesRegex(ValueError, "runner"):
            self.run_once()
        self.suite = SyntheticSuite()
        for observed in (dict(approved, map_profile="compact_v1"),
                         dict(approved, benchmark="micro"), dict(approved, arena_suite_version=100)):
            with self.subTest(observed=observed):
                if observed["arena_suite_version"] == 99:
                    self.owner["suite"] = observed
                else:
                    self.owner["suite"] = approved
                self.suite.inspect = lambda: observed
                with self.assertRaisesRegex(ValueError, "suite"):
                    self.run_once()
                self.assertEqual(list(self.root.iterdir()), [])

    def test_unapproved_engine_build_does_not_consume_the_pool(self):
        self.outputs["godot"] = "4.6.stable.official.111111111"
        with self.assertRaisesRegex(ValueError, "execution"):
            self.run_once()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_runtime_drift_invalidates_a_pair_and_cannot_be_retried(self):
        def change_machine(*args):
            self.outputs["sysctl"] = "Apple M5"
            return synthetic_pair(*args)
        self.suite.play = change_machine
        with self.assertRaisesRegex(ValueError, "changed"):
            self.run_once()
        self.assertFalse(list(self.root.glob("*/report.json")))
        self.outputs["sysctl"] = "Apple M4"
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.run_once()

    def test_unverified_evidence_never_reaches_review(self):
        def mislabel(manifest, traces, reason, agent, group, alive, held):
            game = manifest["games"][0]
            game.update(termination_reason=reason, winner_agent=agent, winner_group=group,
                        final_alive_counts=alive)
            manifest.update(counts={agent: 1, "unresolved": 1}, termination_counts={reason: 1, "turn_limit": 1})
            traces[0]["winner_agent"] = agent
            traces[0]["history"][0].update(alive_after=alive, command_hex_capture_completed=held)

        both = dict(terran=1, zerg=1)
        single = dict(terran=True, zerg=False)
        for change in (lambda m, t: m.update(map_profile="compact_v1"),
                       lambda m, t: mislabel(m, t, "simultaneous_command_hex_capture",
                                "challenger", "terran", both, dict(terran=True, zerg=True)),
                       lambda m, t: mislabel(m, t, "command_hex_capture", "draw", "", both, single),
                       lambda m, t: mislabel(m, t, "command_hex_capture", "champion", "zerg", both, single),
                       lambda m, t: mislabel(m, t, "command_hex_capture", "challenger", "terran",
                                                         dict(terran=1, zerg=0), single),
                       lambda m, t: t[1]["history"][0].update(command_hex_capture_completed=single),
                       lambda m, t: m["games"][0].update(max_turns=0),
                       lambda m, t: m["champion_settings"].update(own_max_plans=5),
                       lambda m, t: m["games"][0].update(winner_group="zerg"),
                       lambda m, t: t[0]["decision_times_ms"][0].update(zerg=-1)):
            def corrupt(*args):
                manifest, traces = synthetic_pair(*args)
                change(manifest, traces)
                return manifest, traces

            with tempfile.TemporaryDirectory() as temp, \
                    patch.object(self.suite, "play", side_effect=corrupt):
                self.root = Path(temp)
                with self.assertRaises(ValueError):
                    self.run_once()
                self.assertFalse(list(self.root.glob("*/report.json")))

    def test_missing_or_changed_opening_never_reaches_review(self):
        for field, value, repeat in [
            ("state_before", None, 0), ("base_scenario_id", "", 0),
            ("start_sha256", None, 0), ("start_sha256", "a"*64, 0),
            ("state_before", {"turn": 9}, 0), ("base_scenario_id", "another", 0),
            ("max_turns", 2, 0), ("state_before", {"turn": 9}, 1),
            ("base_scenario_id", "another", 1),
        ]:
            def corrupt(*args):
                manifest, traces = synthetic_pair(*args)
                if args[1].name == str(repeat):
                    for i in range(2 if repeat else 1):
                        game = manifest["games"][i]
                        if field == "state_before":
                            traces[i]["history"][0][field] = value
                            game["start_sha256"] = hashlib.sha256(json.dumps(value).encode()).hexdigest()
                        else:
                            game[field] = value
                return manifest, traces

            with self.subTest(field=field, repeat=repeat), tempfile.TemporaryDirectory() as temp:
                self.root = Path(temp)
                self.suite.play = corrupt
                with self.assertRaisesRegex(ValueError, "opening"):
                    self.run_once()
                self.assertFalse(list(self.root.glob("*/report.json")))

    def test_timeout_consumes_every_opening_even_with_renamed_pool(self):
        with patch.object(self.suite, "play", side_effect=subprocess.TimeoutExpired("fixture", 1)) as run:
            report = self.run_once()
            self.assertEqual((report["verdict"], report["stop"]), ("inconclusive", "seconds_cap"))
            self.assertEqual(report["metrics"]["games"], 0)
            self.registry["datasets"][0]["source_id"] = "renamed"
            self.record["data_sources"][0]["source_id"] = "renamed"
            self.record["frozen_conditions"]["fixture_or_seed_source"] = "renamed"
            self.owner["claim_id"] = "different"
            self.owner["conditions_sha256"] = gate.conditions_digest(self.record)
            with self.assertRaisesRegex(ValueError, "consumed"):
                self.run_once()
            self.assertEqual(run.call_count, 1)

    def test_audit_from_another_freeze_stays_blocked(self):
        self.checks["conditions_sha256"] = "b" * 64
        report = self.run_once()
        self.assertEqual(report["verdict"], "blocked")
        self.assertIn("safeguards belong to another freeze", report["reasons"])

    def test_synthetic_full_sample_reaches_real_review_with_bound_audit(self):
        def wins(*args):
            manifest, traces = synthetic_pair(*args)
            manifest.update(counts={"challenger": 2}, termination_counts={"elimination": 2})
            alive = dict(terran=0, zerg=1)
            manifest["games"][1].update(status="terminal", termination_reason="elimination",
                                        winner_agent="challenger", winner_group="zerg", final_alive_counts=alive)
            traces[1]["winner_agent"] = "challenger"
            traces[1]["history"][0]["alive_after"] = alive
            return manifest, traces

        self.suite.play = wins
        report = self.run_once()
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(report["metrics"]["interval_95"], [1, 1])
        self.assertEqual(report["metrics"]["games"], 8)
        out = self.root / self.checks["conditions_sha256"]
        self.assertEqual(json.loads((out / "report.json").read_text()), report)
        self.assertEqual(len(list(out.glob("*/traces.jsonl"))), 4)
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.run_once()

    def test_repeated_pairs_verify_both_seats_and_include_turn_limits(self):
        with patch.object(self.suite, "play", wraps=self.suite.play) as play:
            report = self.run_once()
        self.assertEqual(play.call_count, 4)
        self.assertEqual(report["stop"], "sample_cap")
        self.assertEqual(report["verdict"], "inconclusive")
        self.assertEqual(report["metrics"]["turn_caps"], 4)
        self.assertEqual(report["timing"]["champion"], dict(decisions=8, p50_ms=15, p95_ms=45, misses=0))
        self.assertEqual(report["metrics"]["max_decision_ms"], 45)
        self.assertEqual(report["metrics"]["score_unresolved_as_losses"], .5)
        self.assertEqual([row["repeat"] for row in report["games"]], [0, 0, 1, 1]*2)


def synthetic_pair(path, folder, godot, revision, timeout, log):
    plan = json.loads(path.read_text())
    seed, = plan["seeds"]
    manifest = dict(code_revision=revision, rules_version=revision, benchmark="decisive_full_game", arena_suite_version=99,
                    map_profile="synthetic", games=[], counts={"challenger": 1, "unresolved": 1},
                    termination_counts={"elimination": 1, "turn_limit": 1})
    for role in ("champion", "challenger"):
        profile = plan[role]
        manifest[role + "_profile"] = profile["name"]
        manifest[role + "_search_simulations"] = 2
        manifest[role + "_settings"] = dict(evaluator="handwritten", policy="opponent_response",
                exploration_profile="greedy", exploration_seed=0, fixed_other_group_actions={},
                own_max_actions_per_unit=8, opponent_max_actions_per_unit=8, evaluator_settings={},
                distinct_threats=False, selective_depth=False, joint_edits=False,
                own_max_plans=profile["own"], opponent_max_plans=profile["replies"])
    traces = []
    for side, other in [("terran", "zerg"), ("zerg", "terran")]:
        win = side == "terran"
        pair = f"fixture-s{seed}"
        trace = dict(pair_id=pair, game_id=pair + "-challenger-" + side,
                     winner_agent="challenger" if win else "unresolved")
        search = dict(decisions=1, simulations=1)
        state = dict(seed=seed)
        manifest["games"].append(dict(trace, valid=True, base_scenario_id="fixture",
                 start_sha256=hashlib.sha256(json.dumps(state).encode()).hexdigest(), scenario_seed=seed, turns_played=1, max_turns=1,
                 challenger_group=side, champion_group=other, champion_search=search, challenger_search=search,
                 winner_group=side if win else "", status="terminal" if win else "turn_limit",
                 termination_reason="elimination" if win else "turn_limit"))
        alive = dict(terran=1, zerg=0 if win else 1)
        manifest["games"][-1]["final_alive_counts"] = alive.copy()
        traces.append(dict(trace, decision_times_ms=[dict(terran=15, zerg=45)],
                           history=[dict(state_before=state, alive_after=alive, command_hex_capture_completed=dict(terran=win, zerg=False),
                                         terran_search_simulations=1, zerg_search_simulations=1,
                                         terran_actions=[], zerg_actions=[])]))
    return manifest, traces
