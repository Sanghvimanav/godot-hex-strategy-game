"""Public #155 contract rehearsal. No caller-supplied pools or approvals."""
import json
import subprocess
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    from ml.tests.test_full_game_gate import sample, gate
except ModuleNotFoundError:
    from test_full_game_gate import sample, gate

import confirmation
import synthetic_confirmation as fixture


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after headless import")
class SyntheticConfirmationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        runtime = patch.object(confirmation, "local_conditions", confirmation.arena.local_conditions)
        runtime.start()
        self.addCleanup(runtime.stop)
        self.record, self.registry, *_ = sample(openings=2)
        plan = self.record["frozen_conditions"]["plan"]
        self.record["frozen_conditions"] = confirmation.local_conditions(plan, fixture.REVISION, "synthetic")
        self.digest = gate.conditions_digest(self.record)
        self.screen = dict(challenger=plan["challenger"], code_revision="git:" + fixture.REVISION,
                           selection="qualified", specialist_review="cleared")
        self.owner = dict(version=gate.VERSION, claim_id="public-rehearsal", conditions_sha256=self.digest,
                          reviewed_screen=self.screen.copy(), suite=dict(benchmark="decisive_full_game",
                          arena_suite_version=1, map_profile="synthetic_duel_v1"))
        self.suite = fixture.PublicDuels(self.root / self.digest, self.digest)

    def run_once(self):
        with patch.object(confirmation.arena, "clean_revision", return_value=fixture.REVISION):
            return confirmation.run(self.record, self.registry, self.root, owner=self.owner,
                                    screen=self.screen, suite=self.suite, audit=self.suite.audit)

    def test_public_duels_replay_both_seats_and_cannot_qualify_or_retry(self):
        report = self.run_once()
        self.assertEqual(report["verdict"], "blocked")
        self.assertEqual([(row["seed"], row["faction"]) for row in report["games"]],
                         [(seed, side) for seed in (900000, 900001) for side in ("terran", "zerg")])
        self.assertTrue(report["safeguards"]["synthetic_replay_verified"])
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.run_once()

    def test_repeated_engine_leak_never_reaches_review(self):
        run = subprocess.run

        def leaky_engine(command, **kwargs):
            result = run(command, **kwargs)
            if command[-1] == "900001":
                prefix, wire = result.stdout.split("PUBLIC_DUELS=")
                data = json.loads(wire)
                turn = data["games"][0]
                turn["observations"]["terran"]["groups"][1] = turn["state_before"]["groups"][1]
                result.stdout = prefix + "PUBLIC_DUELS=" + json.dumps(data)
            return result

        with patch.object(subprocess, "run", side_effect=leaky_engine):
            with self.assertRaisesRegex(ValueError, "observation"):
                self.run_once()
        self.assertFalse(list(self.root.glob("*/report.json")))

    def test_summary_rows_alone_cannot_attest_to_replay(self):
        rows = [dict(seed=seed, repeat=0, faction=side)
                for seed in (900000, 900001) for side in ("terran", "zerg")]
        with self.assertRaisesRegex(ValueError, "missing public pair"):
            self.suite.audit(rows)

    def test_pair_process_is_interrupted_when_budget_expires(self):
        path = self.root / "plan.json"
        path.write_text(json.dumps({"seeds": [900000]}))
        with self.assertRaises(subprocess.TimeoutExpired):
            self.suite.play(path, self.root, "godot", fixture.REVISION, .001, None)

    def test_archive_tampering_invalidates_replay(self):
        report = self.run_once()
        path = self.root / self.digest / "0" / "traces.jsonl"
        traces = [json.loads(line) for line in path.read_text().splitlines()]
        traces[0]["history"][0]["zerg_actions"] = []
        path.write_text("".join(json.dumps(trace) + "\n" for trace in traces))
        with self.assertRaisesRegex(ValueError, "archived replay"):
            self.suite.audit(report["games"])
