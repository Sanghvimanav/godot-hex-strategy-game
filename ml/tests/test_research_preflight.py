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


def example(flag="joint_edits", root=ROOT):
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    item = plan("exp-opening-check", [25458, 33377], "Check opening activation.", flag)
    item.update(control_revision="git:" + sha, opponents=["fixed@git:" + sha])
    item["record"]["frozen_conditions"].update(code_revision="git:" + sha, rules_version=sha)
    return item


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
