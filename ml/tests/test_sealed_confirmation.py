"""Public synthetic evidence only. No live openings, Godot or shared ledgers."""
import sys
from pathlib import Path
import unittest

sys.path.append(str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import sealed_confirmation as cli


class SealedConfirmation(unittest.TestCase):
    def test_partial_report_retains_turn_caps_and_both_assignments_without_safeguards(self):
        games = [dict(seed=101, faction="terran", outcome="turn_cap", max_decision_ms=3500),
                 dict(seed=101, faction="zerg", outcome="win", max_decision_ms=4800)]
        summary = cli.summary(games, planned=12)
        self.assertEqual(summary["verified"], 2)
        self.assertFalse(summary["complete"])
        split = [dict(game, seed=102, outcome="loss" if game["faction"] == "terran" else "win")
                 for game in games]
        self.assertEqual(cli.summary(games + split, 4)["interval_95"], [0.5, 1.0])
        self.assertIsNone(cli.summary([], 12)["interval_95"])
        self.assertEqual(summary["resolution"], 0.5)
        self.assertEqual(summary["score"], 1)
        self.assertEqual(summary["score_unresolved_as_losses"], 0.5)
        self.assertEqual(summary["by_faction"]["terran"], {"turn_cap": 1})
        self.assertEqual(summary["by_faction"]["zerg"], {"win": 1})
        self.assertEqual(summary["max_decision_ms"], 4800)
        self.assertNotIn("verdict", summary)
        self.assertNotIn("101", str(summary))

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "custody"

    def test_first_use_requires_explicit_clearance_and_never_replaces_existing_custody(self):
        with self.assertRaises(ValueError):
            cli.initialize(self.root, False)
        self.assertFalse(self.root.exists())
        cli.initialize(self.root, True)
        registry = cli.inventory(self.root)
        self.assertEqual(registry["retired"], [])
        self.assertEqual(registry["datasets"], [])
        with self.assertRaises(FileExistsError):
            cli.initialize(self.root, True)
        (self.root / "consumed.sqlite").unlink()
        with self.assertRaises(ValueError):
            cli.inventory(self.root)
        self.assertFalse((self.root / "consumed.sqlite").exists())

    def test_pool_is_stratified_excludes_retirements_and_historical_public_openings(self):
        registry = dict(datasets=[dict(source_id="former", pool="sealed", seeds=[107])], retired=["former"])
        with self.assertRaises(ValueError):
            cli.draw(registry, 5, lambda: 101)
        candidates = iter([107, 710013, 640001, 873000, 873015, 101, 102, 103, 104, 105, 106, *range(1, 65)])
        with self.assertRaises(StopIteration):
            cli.draw(registry, 6, lambda: next(candidates))

    def prepare(self, seconds=3600):
        from unittest.mock import patch

        def probe(cmd, **kwargs):
            if cmd[0] == "git":
                if cmd[-1].endswith(":hex-strategy-game/src"):
                    return self.execution_tree if cmd[-1].startswith("a"*40) else "91b08b32cd6521cc22464d6d9d04b2d17fb7d270"
                return "a" * 40 if cmd[1] == "rev-parse" else ""
            return {"sysctl": "Apple M4", "godot": "4.6.stable.official.89cea1439"}[cmd[0]]

        for item in (patch("platform.system", return_value="Darwin"), patch("platform.platform", return_value="Mac"),
                     patch("subprocess.check_output", side_effect=probe)):
            item.start()
            self.addCleanup(item.stop)
        cli.initialize(self.root, True)
        seeds = iter(range(900000, 900006))
        return cli.freeze(self.root, 6, seconds, lambda: next(seeds))

    def test_freeze_is_immutable_and_requires_external_approval(self):
        import json
        proposal = self.prepare()
        self.assertNotIn("seeds", proposal)
        self.assertFalse((self.root / "owner.json").exists())
        with self.assertRaises(FileExistsError):
            cli.freeze(self.root, 6, 3600, lambda: self.fail("redrawn"))
        record = json.loads((self.root / "planned.json").read_text())
        self.assertEqual(record["frozen_conditions"]["plan"]["game_cap"], 12)
        self.assertEqual(cli.inventory(self.root)["datasets"][0]["seeds"], list(range(900000, 900006)))
        self.assertEqual(proposal["version"], "full-game-v2")

    def test_wrong_digest_blocks_before_reservation_and_timeout_consumes_pool_once(self):
        import json
        import subprocess
        from research_resources import Admission, Conditions

        proposal = self.prepare(seconds=5)
        from datetime import datetime, timezone
        admission = Admission(self.root / "admission", probe=lambda: Conditions(True, False, False, True),
                              clock=lambda: datetime(2026, 12, 28, 17, tzinfo=timezone.utc))

        class Synthetic:
            calls = 0
            delayed = False

            def inspect(self):
                if self.calls and not self.delayed:
                    self.delayed = True
                    # The post-pair probe must be timed too, before verifying or crediting rows.
                    subprocess.run([sys.executable, "-c", "import time; time.sleep(2)"], check=True)
                    raise AssertionError("post-pair inspection outlived its budget")
                return dict(benchmark="decisive_full_game", map_profile="economy_transfer_v1", arena_suite_version=1)

            def play(self, *args):
                self.calls += 1
                return {}, []

        suite = Synthetic()
        screen = dict(code_revision="git:" + proposal["revision"], selection="qualified",
                      specialist_review="cleared", challenger=dict(name="vanguard_sentinel", own=4, replies=4))
        (self.root / "screen.json").write_text(json.dumps(screen))
        owner = dict(reviewed_screen=screen, conditions_sha256="bad", version=proposal["version"],
                     suite=suite.inspect(), claim_id="synthetic")
        approved = self.root / "owner.json"
        approved.write_text(json.dumps(owner))
        with self.assertRaises(ValueError):
            cli.dispatch(self.root, admission, suite, run=True)
        self.assertEqual(admission.report()["games"]["reserved"], 0)
        owner.update(conditions_sha256=proposal["conditions_sha256"])
        approved.write_text(json.dumps(owner))
        self.execution_tree = "91b08b32cd6521cc22464d6d9d04b2d17fb7d270"
        with self.assertRaisesRegex(ValueError, "screen"):
            cli.dispatch(self.root, admission, suite, run=True)
        screen.update(signed_review_ref="synthetic-review", source_tree=self.execution_tree,
                      measured_revision="git:e5f3777ea3f0a096e679b439ae22c75bb8e0d1f5")
        (self.root / "screen.json").write_text(json.dumps(screen))
        approved.write_text(json.dumps(owner))
        self.execution_tree = "b"*40
        with self.assertRaisesRegex(ValueError, "source"):
            cli.dispatch(self.root, admission, suite, run=True)
        self.execution_tree = screen["source_tree"]
        cli.dispatch(self.root, admission, suite, run=False)
        self.assertEqual(suite.calls, 0)
        report = cli.dispatch(self.root, admission, suite, run=True)
        self.assertEqual(suite.calls, 1)
        self.assertEqual(report["stop"], "seconds_cap")
        self.assertEqual(report["verified"], 0)
        self.assertEqual(report["verdict"], "blocked")
        self.assertEqual(admission.report()["games"]["used"], 2)
        with self.assertRaisesRegex(ValueError, "consumed"):
            cli.dispatch(self.root, admission, suite, run=True)
        self.assertEqual(suite.calls, 1)
        archive = self.root / owner["conditions_sha256"]
        raw_report = archive / "report.json"
        summary = cli.report(self.root)
        self.assertEqual(summary["verdict"], "blocked")
        findings = dict(conditions_sha256=proposal["conditions_sha256"], unfamiliar_improvement=True,
                        no_critical_failures=True, no_major_league_weakness=True, fair_information=True,
                        legal_play=True, material_faction_regressions=dict(terran=False, zerg=False),
                        family_deltas={"synthetic": 0})
        audit = archive / "audit.json"
        audit.write_text(json.dumps(dict(report_sha256="wrong", safeguards=findings)))
        with self.assertRaises(ValueError):
            cli.assess(self.root)
        audit.write_text(json.dumps(dict(report_sha256=summary["report_sha256"], safeguards=findings)))
        self.assertEqual(cli.assess(self.root)["verdict"], "inconclusive")
        self.assertEqual(json.loads(raw_report.read_text())["verdict"], "blocked")
        self.assertEqual(suite.calls, 1)

    def test_cli_requires_explicit_first_use(self):
        with self.assertRaises(ValueError):
            cli.main(["init", str(self.root)])
        self.assertFalse(self.root.exists())
        cli.main(["init", str(self.root), "--first-pool-no-private-exclusions"])
        self.assertEqual(cli.inventory(self.root)["retired"], [])
