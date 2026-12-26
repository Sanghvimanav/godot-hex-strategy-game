"""Exercise the offline preflight via scripts/ai, with no controller root."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
from handwritten_arena import identity
from research_pilot import plan
from research_preflight import check_trace


def example(flag="joint_edits", root=ROOT):
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    item = plan("exp-opening-check", [25458, 33377], "Check opening activation.", flag)
    item.update(control_revision="git:" + sha, opponents=["fixed@git:" + sha])
    item["record"]["frozen_conditions"].update(code_revision="git:" + sha, rules_version=sha)
    return item


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.profile = dict(own=2, replies=4)
        self.trace = dict(
            generated=dict(own=3, opponent=5), considered=dict(own=2, opponent=4),
            simulations_run=8, selected_rank=0, selected_score=1, selected_actions=[1],
            ranked=[dict(actions=[i], proposal_score=1, worst_case_score=1, average_score=2,
                         pruned=False, worst_response_actions=[i+2]) for i in (1, 2)])
        self.decision = dict(trace=self.trace, simulations=8, actions=[1])

    def test_requires_complete_unselected_row(self):
        row = self.trace["ranked"][1]
        for key in list(row):
            value = row.pop(key)
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_trace(self.decision, self.profile)
            row[key] = value

    def test_idle_fallback_requires_empty_replies(self):
        self.trace["generated"]["opponent"] = 0
        self.trace["considered"]["opponent"] = 1
        self.trace["simulations_run"] = self.decision["simulations"] = 2
        self.trace["ranked"][0]["worst_response_actions"] = []
        with self.assertRaises(ValueError):
            check_trace(self.decision, self.profile)
        self.trace["ranked"][1]["worst_response_actions"] = []
        check_trace(self.decision, self.profile)

    def check_replacement(self, flag, valid, invalid):
        self.profile["flags"] = {flag: True}
        self.trace[flag] = valid
        check_trace(self.decision, self.profile)
        for changes in invalid:
            self.trace[flag] = valid | changes
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check_trace(self.decision, self.profile)
        self.trace[flag] = valid.copy()
        del self.trace[flag]["slot"]
        with self.assertRaises(ValueError):
            check_trace(self.decision, self.profile)

    def test_joint_edit_requires_ranked_plan_and_matching_selection(self):
        event = dict(reason="replaced", eligible=True, replaced=True, added=[1], removed=[9],
                     slot=1, selected=True)
        self.check_replacement("joint_edits", event, [
            dict(slot=-1), dict(slot=0), dict(slot=2), dict(selected=False),
            dict(added=[2]), dict(added=[9, 8], selected=False)])

    def test_distinct_threat_requires_an_unused_reply_for_eligibility(self):
        self.profile["flags"] = {"distinct_threats": True}
        event = self.trace["distinct_threats"] = dict(
            eligible=True, slot=3, reason="no_new_coverage", replaced=False, worst_for_selected=False)
        check_trace(self.decision, self.profile)
        self.trace["generated"]["opponent"] = 4
        with self.assertRaises(ValueError):
            check_trace(self.decision, self.profile)
        event.update(eligible=False, slot=-1, reason="source_exhausted")
        check_trace(self.decision, self.profile)

    def test_distinct_threat_requires_matching_worst_ranks(self):
        event = dict(reason="replaced", eligible=True, replaced=True, added=[3], removed=[9],
                     slot=3, worst_ranks=[0], worst_for_selected=True)
        self.check_replacement("distinct_threats", event, [
            dict(slot=-1), dict(slot=4), dict(worst_for_selected=False),
            dict(worst_ranks=[0, 1]), dict(worst_ranks=[], worst_for_selected=False)])


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT for offline opening diagnostics")
class PreflightTests(unittest.TestCase):
    def validate(self, item, root=ROOT):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "plan.json"
            path.write_text(json.dumps(item))
            return subprocess.run([root / "scripts/ai", "experiment", "validate", path],
                                  cwd=work, capture_output=True, text=True,
                                  env=dict(os.environ, PYTHON=sys.executable), timeout=120)

    def test_fails_closed_on_other_revision(self):
        item = example()
        item["record"]["frozen_conditions"]["code_revision"] = "git:" + "a"*40
        result = self.validate(item)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("same revision", result.stderr)

    def test_rejects_infeasible_or_unsupported_comparisons(self):
        for item, problem in [(example("selective_depth"), "equal work"),
                              (example(None), "single flag"),
                              (example(), "infeasible")]:
            if problem == "infeasible":
                item["budget"]["compute_seconds"] = 1
            with self.subTest(problem=problem):
                result = self.validate(item)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(problem, result.stderr)

    def test_rejects_unmatched_search_width_or_unregistered_seed(self):
        item = example()
        item["record"]["frozen_conditions"]["handwritten_evaluator"] = identity(
            dict(name="fixed", own=3, replies=4))
        result = self.validate(item)
        self.assertEqual(result.returncode, 1)
        self.assertIn("equal work", result.stderr)
        item = example()
        item["record"]["frozen_conditions"]["seeds"][0] = 999999999
        result = self.validate(item)
        self.assertEqual(result.returncode, 1)
        self.assertIn("registered", result.stderr)

    def test_reports_inert_openings_without_submitting_games(self):
        result = self.validate(example("distinct_threats"))
        self.assertEqual(result.returncode, 2, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "inactive")
        self.assertEqual(report["games_launched"], 0)
        self.assertEqual(report["runs"], 2)
        self.assertEqual(report["changed_orders"], 0)
        self.assertEqual(report["replacements"], 0)
        self.assertEqual([(r["seed"], r["seat"]) for r in report["decisions"]],
                         [(25458, "terran"), (25458, "zerg"), (33377, "terran"), (33377, "zerg")])

    def test_joint_edit_reports_selected_replacement(self):
        item = example()
        item["record"]["frozen_conditions"]["seeds"][1] = 191757
        result = self.validate(item)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["replacements"], 1)
        self.assertTrue(report["decisions"][-1]["selected"])
        self.assertEqual(report["changed_orders"], 1)

    def test_missing_control_trace_blocks_validation(self):
        # A temporary commit simulates a policy losing diagnostics on the control.
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp)
            subprocess.run(["git", "clone", "--local", "--quiet", ROOT, clone], check=True)
            scene = clone / "hex-strategy-game/tools/research_preflight.gd"
            scene.write_text(scene.read_text().replace("settings.trace_replacements = true",
                                                       'settings.trace_replacements = role == "challenger"'))
            subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                            "commit", "--quiet", "-am", "Omit control trace"], cwd=clone, check=True)
            result = self.validate(example(root=clone), clone)
            self.assertEqual(result.returncode, 1)
            self.assertIn("trace", result.stderr)
            self.assertFalse(result.stdout)
