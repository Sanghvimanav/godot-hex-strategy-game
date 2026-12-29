"""Synthetic custody, local probes and a public report. No live game or private input."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import sealed_confirmation as cli


class CommandConfirmation(unittest.TestCase):
    def test_report_distinguishes_command_resolution_from_elimination_by_seat(self):
        games = [dict(seed=102, faction="terran", outcome="win", termination_reason="command_hex_capture",
                      max_decision_ms=75),
                 dict(seed=102, faction="zerg", outcome="loss", termination_reason="elimination",
                      max_decision_ms=100)]
        summary = cli.summary(games, 12)
        self.assertEqual(summary["termination_by_faction"],
                         {"terran": {"command_hex_capture": 1}, "zerg": {"elimination": 1}})
        self.assertEqual(summary["score"], 0.5)

    def test_command_draw_filters_geometry_across_public_prior_and_current_openings(self):
        # 911683 has the deployment of 900004. 912124 matches public start 103.
        # 911139 matches 910008 even though they differ in starting stores.
        registry = dict(datasets=[dict(source_id="former", pool="sealed", seeds=[900004])],
                        retired=["former"])
        candidates = iter([900004, 911683, 912124, *range(910005, 910009), 911139, 910009, 910010])
        self.assertEqual(cli.draw(registry, 6, candidates.__next__, command=True),
                         list(range(910005, 910011)))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "custody"
        self.folder = self.root / "economy_command_v1"

    def test_empty_custody_cannot_start_a_command_followup(self):
        cli.initialize(self.root, True)
        with self.assertRaisesRegex(ValueError, "prior"):
            cli.main(["freeze", str(self.root), "--command", "--openings", "6", "--seconds", "3600"])
        self.assertFalse(self.folder.exists())

    def prior_attempt(self):
        def probe(cmd, **kwargs):
            if cmd[0] == "git":
                if cmd[-1].endswith(":hex-strategy-game/src"):
                    return "91b08b32cd6521cc22464d6d9d04b2d17fb7d270"
                return "a" * 40 if cmd[1] == "rev-parse" else ""
            return {"sysctl": "Apple M4", "godot": "4.6.stable.official.89cea1439"}[cmd[0]]

        for item in (patch("platform.system", return_value="Darwin"), patch("platform.platform", return_value="Mac"),
                     patch("subprocess.check_output", side_effect=probe)):
            item.start()
            self.addCleanup(item.stop)
        cli.initialize(self.root, True)
        seeds = list(range(900000, 900006))
        proposal = cli.freeze(self.root, 6, 3600, iter(seeds).__next__)
        folder = self.root / proposal["conditions_sha256"]
        folder.mkdir()
        owner = dict(version="full-game-v2", claim_id="prior", conditions_sha256=proposal["conditions_sha256"])
        (self.root / "owner.json").write_text(json.dumps(owner))
        record = json.loads((self.root / "planned.json").read_text())
        (folder / "freeze.json").write_text(json.dumps(dict(owner=owner, record=record,
                                                             registry=cli.inventory(self.root))))
        raw = json.dumps(dict(games=[dict(seed=s, faction=f, outcome="turn_cap", max_decision_ms=1)
                                     for s in seeds for f in ("zerg", "terran")],
                              stop="sample_cap", elapsed_seconds=120))
        (folder / "report.json").write_text(raw)
        (folder / "settlement.json").write_text(json.dumps(dict(games=12, seconds=121,
            report_sha256=hashlib.sha256(raw.encode()).hexdigest())))
        with closing(sqlite3.connect(self.root / "consumed.sqlite")) as db, db:
            keys = ["claim:prior", "pool:economy-transfer-127", *(f"seed:{s}" for s in seeds)]
            db.executemany("INSERT INTO claims VALUES (?)", [(key,) for key in keys])

    def test_followup_preserves_the_archive_and_ledger_and_never_redraws(self):
        self.prior_attempt()
        originals = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        candidates = iter([900004, 911683, *range(910005, 910011)])
        proposal = cli.freeze(self.root, 6, 3600, candidates.__next__, command=True)
        self.assertEqual(proposal["version"], "full-game-v3")
        self.assertEqual(proposal["games"], 12)
        self.assertEqual(proposal["incremental_usd"], 0)
        record = json.loads((self.folder / "planned.json").read_text())
        self.assertEqual(record["frozen_conditions"]["plan"]["seeds"], list(range(910005, 910011)))
        self.assertEqual(record["experiment_id"], "exp-sentinel-command-127")
        self.assertEqual(cli.main(["report", str(self.root)])["outcomes"], {"turn_cap": 12})
        self.assertTrue(all(p.read_bytes() == raw for p, raw in originals.items()))
        with self.assertRaises(FileExistsError):
            cli.freeze(self.root, 6, 3600, candidates.__next__, command=True)

    def test_preflight_checks_prior_claims_and_run_consumes_the_followup_once(self):
        from datetime import datetime, timezone
        import subprocess
        from research_resources import Admission, Conditions

        self.prior_attempt()
        proposal = cli.freeze(self.root, 6, 3600, iter(range(910005, 910011)).__next__, command=True)
        admission = Admission(self.root / "admission", probe=lambda: Conditions(True, False, False, True),
                              clock=lambda: datetime(2026, 12, 28, 17, tzinfo=timezone.utc))

        class Synthetic:
            def inspect(self):
                return dict(benchmark="decisive_full_game", map_profile="economy_command_v1", arena_suite_version=2)

            def play(self, *args):
                raise subprocess.TimeoutExpired("synthetic", 3600)

        suite = Synthetic()
        screen = dict(code_revision="git:" + proposal["revision"], selection="qualified",
                      specialist_review="cleared", challenger=dict(name="vanguard_sentinel", own=4, replies=4),
                      signed_review_ref="synthetic-review", source_tree="91b08b32cd6521cc22464d6d9d04b2d17fb7d270",
                      measured_revision="git:e5f3777ea3f0a096e679b439ae22c75bb8e0d1f5")
        (self.folder / "screen.json").write_text(json.dumps(screen))
        owner = dict(reviewed_screen=screen, conditions_sha256=proposal["conditions_sha256"], version="full-game-v3",
                     suite=suite.inspect(), claim_id="prior")
        approved = self.folder / "owner.json"
        approved.write_text(json.dumps(owner))
        with self.assertRaisesRegex(ValueError, "consumed"):
            cli.dispatch(self.root, admission, suite, run=True, command=True)
        self.assertEqual(admission.report()["games"]["reserved"], 0)
        owner.update(claim_id="new")
        approved.write_text(json.dumps(owner))
        self.assertFalse(cli.dispatch(self.root, admission, suite, run=False, command=True)["claimed"])
        result = cli.dispatch(self.root, admission, suite, run=True, command=True)
        self.assertEqual(result["stop"], "seconds_cap")
        self.assertEqual(cli.main(["report", str(self.root), "--command"])["verified"], 0)
        self.assertEqual(cli.main(["report", str(self.root)])["verified"], 12)
        self.assertEqual(admission.report()["games"]["used"], 2)
        with self.assertRaisesRegex(ValueError, "consumed"):
            cli.dispatch(self.root, admission, suite, run=True, command=True)

    def test_rejects_changed_budget_or_missing_prior_claim_before_drawing(self):
        self.prior_attempt()
        with self.assertRaisesRegex(ValueError, "six Command openings"):
            cli.freeze(self.root, 12, 3600, lambda: self.fail("drawn"), command=True)
        with closing(sqlite3.connect(self.root / "consumed.sqlite")) as db, db:
            db.execute("DELETE FROM claims WHERE key='seed:900004'")
        with self.assertRaisesRegex(ValueError, "missing prior claims"):
            cli.freeze(self.root, 6, 3600, lambda: self.fail("drawn"), command=True)
        self.assertFalse(self.folder.exists())
