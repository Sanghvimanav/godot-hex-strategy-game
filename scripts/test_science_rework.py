"""Synthetic scientific review rounds. No external processes or research."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import factory_science as science
import science_fit as fit
import science_rework as rules


class Revisions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "enabled").write_text("319/266/S01")
        self.enterContext(patch.object(science, "FOLDER", self.root))
        self.enterContext(patch.object(science, "publish"))
        self.enterContext(patch.object(science, "admission", return_value=("a"*40, {})))
        self.execute = self.enterContext(patch.object(science, "execute"))
        self.plan = dict(records=[dict(frozen_conditions=dict(protocol=dict(min_disagreements=2)))])
        self.enterContext(patch.object(science, "propose", side_effect=lambda *args: deepcopy(self.plan)))
        verdict = self.verdict(self.plan, ["targets", "isolation"])
        science.write(self.root / "proposal.json", self.plan)
        science.write(self.root / "verdict.json", verdict)
        self.enterContext(patch.multiple(rules, ORIGINAL=verdict["sha256"],
                                         VERDICT=rules.digest(rules.encode(verdict))))

    def verdict(self, proposal, failed):
        return dict(sha256=rules.digest(rules.encode(proposal)), decision="hold" if failed else "pass",
                    reason="fixture", checks={k: k not in failed for k in science.CHECKS})

    def rounds(self, *results):
        submitted = []

        def review(plan, revision, folder, findings):
            self.assertEqual(len(submitted)+1, len(findings))
            verdict = self.verdict(plan, results[len(submitted)])
            science.write(folder / "verdict.json", verdict)
            submitted.append(verdict["sha256"])
            return verdict

        with patch.object(science, "independent", side_effect=review):
            science.cycle()
            science.cycle()
        self.assertEqual(len(set(submitted)), len(results))

    def test_hold_revise_pass_only_once(self):
        self.rounds(["utility"], [])
        self.execute.assert_called_once()
        proposal = rules.read(self.root / "frozen.json")
        controls = proposal["records"][0]["frozen_conditions"]["protocol"]
        self.assertEqual(controls["min_disagreements"], 4)
        self.assertIn("4 unique", controls["guard"])
        self.assertEqual(controls["rework"]["levels"], dict(isolation=1, targets=1, utility=1))

    def test_prior_hold_tampering_stops_freeze(self):
        def replace(plan, revision, folder, findings):
            changed = self.verdict(plan, [])
            science.write(folder / "verdict.json", changed)
            (self.root / "verdict.json").write_bytes(rules.encode(changed))
            return changed

        with patch.object(science, "independent", side_effect=replace):
            with self.assertRaisesRegex(ValueError, "changed scientific history"):
                science.cycle()
        self.execute.assert_not_called()
        self.assertFalse((self.root / "frozen.json").exists())

    def test_limit_and_no_replay(self):
        self.rounds(["targets"], ["utility"], ["utility"])
        self.execute.assert_not_called()
        self.assertFalse((self.root / "frozen.json").exists())

    def test_no_unavailable_repair(self):
        self.rounds(["limits"])
        self.execute.assert_not_called()

    def test_stale_hold_partial_attempt_and_saved_pass_are_ineligible(self):
        for path in ("game", "child-receipt.json", "frozen.json", "revision-1"):
            marker = self.root / path
            marker.touch()
            self.assertFalse(rules.pending(self.root))
            marker.unlink()
        (self.root / "verdict.json").write_bytes(rules.encode(self.verdict(self.plan, [])))
        self.assertFalse(rules.pending(self.root))

    def test_changed_fingerprint_or_non_boolean_check_cannot_drive_rework(self):
        verdict = self.verdict(self.plan, ["utility"])
        for changed in [dict(sha256="0"*64), dict(checks=verdict["checks"] | {"limits": 1})]:
            with self.assertRaises(ValueError):
                rules.step(self.plan, verdict | changed, science.CHECKS, {})


class Signals(unittest.TestCase):
    def test_common_refinement_only(self):
        work = dict(interrupted=False, completed_stage=2, refinement_stop="complete")
        parent = [dict(unit_id=1)]
        model = fit.team_digest(parent)
        proposal = dict(plans=[dict(actions=[]), dict(actions=parent)], selected_rank=0,
                        refined=[dict(rank=0, worst=1, average=3), dict(rank=1, worst=1, average=2)])
        self.assertTrue(fit.decisive(proposal, work, model, False))
        self.assertFalse(fit.decisive(proposal, work, model, True))
        self.assertFalse(fit.decisive(proposal, work, "missing", False))
        self.assertFalse(fit.decisive(proposal, work | dict(interrupted=True), model, False))
        proposal["refined"][1]["average"] = 3
        self.assertFalse(fit.decisive(proposal, work, model, False))

    def test_conflicts_and_cross_split_aliases_even_for_filtered_rows(self):
        protocol = dict(pools=dict(train=[1], held=[2]), rework=dict(levels=dict(targets=1)),
                        batch=1, min_disagreements=2)
        row = dict(labels=dict(score=1, parent_plan="A"))
        same = ("features", row, "B", False)
        with patch.object(fit, "generate", return_value=([], "fixture")), patch.object(fit, "coverage"):
            for batches, error in [([[same, ("features", row, "C", False)]], "conflicting"),
                                   ([[same], [same]], "held observation")]:
                with patch.object(fit, "targets", side_effect=batches), self.assertRaisesRegex(ValueError, error):
                    fit.collect(protocol, None, None, None, None)
