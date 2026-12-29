"""Public synthetic pairs and a temporary evaluator ledger only."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    from ml.tests.test_confirmation import sample, synthetic_pair
except ModuleNotFoundError:
    from test_confirmation import sample, synthetic_pair

import confirmation
import full_game_gate as gate
import sealed_confirmation as cli
from sentinel_screen import roster


class SyntheticCommand:
    def inspect(self):
        return dict(benchmark="decisive_full_game", map_profile="economy_command_v1", arena_suite_version=2)

    def play(self, *args):
        manifest, traces = synthetic_pair(*args)
        manifest.update(self.inspect(), counts={"challenger": 2},
                        termination_counts={"command_hex_capture": 1, "elimination": 1})
        for role in ("champion", "challenger"):
            manifest[role + "_settings"] = roster()["terran"][manifest[role + "_profile"]]["settings"]
        for game, trace in zip(manifest["games"], traces):
            seed = game["scenario_seed"]
            state = dict(seed=seed, command_hexes=dict(terran=[6, 0], zerg=[-6, 0]))
            capture = game["challenger_group"] == "terran"
            alive = dict(terran=int(capture), zerg=1)
            game.update(base_scenario_id=("central", "flanks", "expansion")[seed % 3],
                        max_turns=60, status="terminal", winner_agent="challenger",
                        winner_group=game["challenger_group"], final_alive_counts=alive,
                        termination_reason="command_hex_capture" if capture else "elimination",
                        start_sha256=hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest())
            trace["winner_agent"] = "challenger"
            trace["history"][0].update(state_before=state, alive_after=alive,
                                       command_hex_capture_completed=dict(terran=True, zerg=False))
        return manifest, traces


class CommandGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "custody"
        cli.initialize(self.root, True)
        self.tree = confirmation.SCREENED_TREE

        def observe(cmd, **kwargs):
            if cmd[0] == "git":
                if cmd[-1].endswith(":hex-strategy-game/src"):
                    return self.tree
                return "a"*40 if cmd[1] == "rev-parse" else ""
            return {"sysctl": "Apple M4", "godot": "4.6.stable.official.89cea1439"}[cmd[0]]

        for item in (patch("platform.system", return_value="Darwin"), patch("platform.platform", return_value="Mac"),
                     patch("subprocess.check_output", side_effect=observe)):
            item.start()
            self.addCleanup(item.stop)
        self.record, self.registry, _, self.audit = sample(openings=6)
        plan = self.record["frozen_conditions"]["plan"]
        plan["challenger"] = dict(name="vanguard_sentinel", own=4, replies=4)
        self.record["promotion_gate"]["gate_version"] = "full-game-v3"
        self.record["frozen_conditions"] = confirmation.local_conditions(plan, "a"*40, "synthetic", command=True)
        self.suite = SyntheticCommand()
        self.screen = dict(challenger=plan["challenger"], code_revision="git:"+"a"*40, selection="qualified",
                           specialist_review="cleared", signed_review_ref="fixture",
                           measured_revision="git:"+confirmation.MEASURED_REVISION, source_tree=self.tree)
        self.audit["conditions_sha256"] = gate.conditions_digest(self.record)
        self.owner = dict(version="full-game-v3", claim_id="new", reviewed_screen=self.screen,
                          conditions_sha256=self.audit["conditions_sha256"], suite=self.suite.inspect())

    def run_once(self):
        return confirmation.run(self.record, self.registry, self.root, owner=self.owner,
                                screen=self.screen, suite=self.suite, audit=lambda rows: self.audit)

    def test_capture_and_elimination_with_simultaneous_single_capture_credit_both_seats(self):
        report = self.run_once()
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual([(r["faction"], r["termination_reason"], r["outcome"]) for r in report["games"]],
                         [("terran", "command_hex_capture", "win"), ("zerg", "elimination", "win")] * 6)
        self.assertEqual(report["metrics"]["resolved"], 12)
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.run_once()

    def test_only_screened_source_and_command_suite_can_claim(self):
        for change in (dict(map_profile="economy_transfer_v1"), dict(arena_suite_version=1)):
            self.owner["suite"] = dict(self.suite.inspect(), **change)
            with patch.object(self.suite, "inspect", return_value=self.owner["suite"]):
                with self.assertRaisesRegex(ValueError, "suite"):
                    self.run_once()
        self.owner["suite"] = self.suite.inspect()
        self.tree = "b"*40
        with self.assertRaisesRegex(ValueError, "source"):
            self.run_once()
        self.tree = confirmation.SCREENED_TREE
        self.assertEqual(self.run_once()["metrics"]["games"], 12)

    def test_missing_permanent_ledger_never_starts_another_attempt(self):
        ledger = self.root / "consumed.sqlite"
        ledger.unlink()
        with self.assertRaisesRegex(ValueError, "ledger"):
            self.run_once()
        self.assertFalse(ledger.exists())

    def test_elimination_only_opening_with_consistent_hashes_is_rejected(self):
        def stripped(*args):
            manifest, traces = SyntheticCommand().play(*args)
            for game, trace in zip(manifest["games"], traces):
                state = trace["history"][0]["state_before"]
                del state["command_hexes"]
                game["start_sha256"] = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
            return manifest, traces

        self.suite.play = stripped
        with self.assertRaisesRegex(ValueError, "Command"):
            self.run_once()
        self.assertFalse(list(self.root.glob("*/report.json")))

    def test_assessment_rejects_a_cap_relabelled_as_a_win(self):
        rows = self.run_once()["games"]
        rows[1]["termination_reason"] = "turn_limit"
        result = gate.review(self.record, self.registry, rows, self.audit,
                             approved_version="full-game-v3", approved_conditions_sha256=self.audit["conditions_sha256"])
        self.assertEqual(result["verdict"], "blocked")
