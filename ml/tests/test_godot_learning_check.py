"""Contract of the PR check, independent of an installed engine."""
from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class LearningCheck(unittest.TestCase):
    def setUp(self):
        self.binary = Path(self.enterContext(tempfile.TemporaryDirectory())) / "godot"

    def check(self):
        return subprocess.run(
            [sys.executable, "-m", "scripts.check_godot_learning"],
            cwd=Path(__file__).resolve().parents[2], env=dict(os.environ, GODOT=str(self.binary)),
            capture_output=True, text=True, timeout=10,
        )

    def test_missing_engine_stops_before_discovery(self):
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Godot executable not found", result.stderr)

    def test_failed_import_stops_before_discovery(self):
        self.binary.write_text("#!/bin/sh\nexit 12\n")
        self.binary.chmod(0o700)
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Godot import failed", result.stderr)
        self.assertNotIn("Ran ", result.stderr)


class RequiredCases(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stderr(io.StringIO()))

    def test_another_pass_does_not_replace_a_missing_case(self):
        from scripts.check_godot_learning import run_required

        def substitute():
            pass

        with self.assertRaisesRegex(SystemExit, "required_case"):
            run_required(unittest.TestSuite([unittest.FunctionTestCase(substitute)]), {"required_case"})

    def test_new_cases_cannot_skip_or_fail(self):
        from scripts.check_godot_learning import run_required

        def required_case():
            pass

        for error in (unittest.SkipTest("skip"), AssertionError("failed")):
            def added_case():
                raise error

            suite = unittest.TestSuite(map(unittest.FunctionTestCase, (required_case, added_case)))
            with self.subTest(error=error), self.assertRaises(SystemExit):
                run_required(suite, {"required_case"})
