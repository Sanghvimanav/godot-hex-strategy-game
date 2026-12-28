"""Only synthetic verified-result summaries, never a league or a private trace."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[2] / "hex-strategy-game/tools/mirrored_report.py"


def batch(revision):
    games = []
    for seed, terran, zerg in [
        (710013, "draw", "win"), (710014, "win", "draw"),
        (710057, "loss", "win"), (710068, "draw", "loss"),
        (710069, "win", "loss"), (710070, "draw", "win"),
    ]:
        for side, outcome in [("terran", terran), ("zerg", zerg)]:
            games.append(dict(scenario_seed=seed, challenger_group=side, outcome=outcome,
                              opening_sha256=f"{seed:064x}", verified=True, status="terminal",
                              receipt_sha256=revision + f"{len(games):063x}"))
    return dict(schema=1, protected_set="track-a-v1", pool="development", policy_revision=revision*40,
                conditions=dict(rules_version="v4", opponent="balanced", opponent_revision="c"*40,
                                decision_time_budget_ms=5000, own=4, replies=4), games=games)


class MirroredReport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.history = Path(temp.name) / "history.json"
        self.command("init", batch("a"), 0)

    def command(self, action, evidence, status):
        path = self.history.with_name("batch.json")
        path.write_text(evidence if isinstance(evidence, str) else json.dumps(evidence))
        result = subprocess.run([sys.executable, CLI, action, self.history, path],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_six_targets_pass_but_baneling_flank_reverses(self):
        evidence = batch("b")
        evidence["games"][1]["outcome"] = "loss"
        report = self.command("check", evidence, 1)
        self.assertFalse(report["allow_progression"])
        self.assertEqual(len(report["seats"]), 12)
        targets = {(710013, "terran"), (710014, "terran"), (710057, "zerg"),
                   (710068, "terran"), (710069, "terran"), (710070, "zerg")}
        passed = {(s["scenario_seed"], s["challenger_group"]) for s in report["seats"]
                  if s["verdict"] == "retained"}
        self.assertTrue(targets <= passed)
        reversal, = [s for s in report["seats"] if s["verdict"] == "regression"]
        self.assertEqual((reversal["scenario_seed"], reversal["challenger_group"],
                          reversal["best"]["outcome"], reversal["current"]["outcome"]),
                         (710013, "zerg", "win", "loss"))

    def test_check_is_read_only_and_record_keeps_every_high_after_restart(self):
        improvement = batch("b")
        improvement["games"][0]["outcome"] = "win"
        before = self.history.read_bytes()
        self.assertTrue(self.command("check", improvement, 0)["allow_progression"])
        self.assertEqual(self.history.read_bytes(), before)
        self.assertTrue(self.command("record", improvement, 0)["allow_progression"])
        mixed = batch("d")
        mixed["games"][3]["outcome"] = "loss"
        mixed["games"][4]["outcome"] = "draw"
        report = self.command("record", mixed, 1)
        self.assertEqual([s["verdict"] for s in report["seats"][:5]],
                         ["regression", "retained", "retained", "regression", "improved"])
        self.assertFalse(report["allow_progression"])
        later = self.command("check", batch("e"), 1)
        best = [s["best"] for s in later["seats"]]
        self.assertEqual(best[0]["policy_revision"], "b"*40)
        self.assertEqual(best[0]["receipt_sha256"], improvement["games"][0]["receipt_sha256"])
        self.assertEqual(best[3]["policy_revision"], "a"*40)
        self.assertEqual(best[4]["policy_revision"], "d"*40)
        self.assertEqual(json.loads(self.history.read_text())["batches"], [batch("a"), improvement, mixed])

    def test_reject_incomplete_and_unusable_evidence_without_history_changes(self):
        before = self.history.read_bytes()
        for change in [
            lambda games: games.pop(1), lambda games: games.append(games[1]),
            lambda games: games[1].update(verified=1),
            lambda games: games[1].update(status="turn_limit", outcome="draw"),
            lambda games: games[1].update(outcome="unresolved"),
            lambda games: games[1].update(opening_sha256="f"*64),
            lambda games: games[1].update(receipt_sha256=games[0]["receipt_sha256"]),
            lambda games: games[1].update(receipt_sha256="a"+"0"*63),
            lambda games: games[1].pop("receipt_sha256"),
            lambda games: games[1].update(scenario_seed=710099),
        ]:
            evidence = batch("b")
            change(evidence["games"])
            with self.subTest(game=evidence["games"][1]):
                report = self.command("record", evidence, 1)
                self.assertEqual(len(report["seats"]), 12)
                self.assertFalse(report["allow_progression"])
                self.assertTrue(report["errors"])
                self.assertEqual(self.history.read_bytes(), before)

    def test_only_comparable_conditions_and_development_set_can_progress(self):
        for field, value in dict(opponent="other", rules_version="v5", own=2, replies=2,
                                 decision_time_budget_ms=6000, opponent_revision="d"*40).items():
            evidence = batch("b")
            evidence["conditions"][field] = value
            with self.subTest(field=field):
                report = self.command("check", evidence, 1)
                self.assertEqual(len(report["seats"]), 12)
                self.assertFalse(report["allow_progression"])
                self.assertIn(field, report["errors"])
        for field, value in dict(schema=True, protected_set="other", pool="sealed",
                                 policy_revision="HEAD").items():
            with self.subTest(field=field):
                self.assertFalse(self.command("check", dict(batch("b"), **{field:value}), 2)["allow_progression"])

    def test_cannot_replace_or_rebuild_from_incomplete_history(self):
        before = self.history.read_bytes()
        self.assertFalse(self.command("init", batch("b"), 2)["allow_progression"])
        self.assertEqual(self.history.read_bytes(), before)
        self.history.unlink()
        incomplete = batch("a")
        incomplete["games"].pop()
        self.assertFalse(self.command("init", incomplete, 2)["allow_progression"])
        self.assertFalse(self.history.exists())
        for broken in [{}, dict(schema=2, batches=[batch("a")]), dict(schema=1, batches=[]),
                       dict(schema=1, batches=[incomplete])]:
            self.history.write_text(json.dumps(broken))
            self.assertFalse(self.command("check", batch("b"), 2)["allow_progression"])

    def test_ambiguous_receipt_fields_fail_closed(self):
        raw = json.dumps(batch("b")).replace('"status":', '"status": "turn_limit", "status":', 1)
        self.assertFalse(self.command("check", raw, 2)["allow_progression"])
