"""Public operator commands use isolated test fixtures only."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[2] / "scripts/ai"
sys.path.insert(0, str(CLI.parents[1] / "hex-strategy-game/tools"))


class AiCliTests(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([CLI, *args], capture_output=True, text=True,
                              env=dict(os.environ, PYTHON=sys.executable, GODOT="/missing/godot"))

    def test_doctor_reports_invalid_explicit_godot_even_when_installed(self):
        result = self.invoke("doctor")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GODOT", result.stderr)
        self.assertIn("Python", result.stdout)

    def test_audit_rejects_an_incomplete_queue_without_creating_source_lock(self):
        from research_controller import Controller
        with tempfile.TemporaryDirectory() as tmp:
            queue = Path(tmp)
            with Controller(queue).locked_status():
                pass  # Publish an empty journal for the audit fixture.
            (queue / "queue.lock").unlink()
            before = (queue / "queue.json").read_bytes()
            result = self.invoke("experiment", "audit", tmp)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Incomplete pilot", result.stderr)
            self.assertFalse((queue / "queue.lock").exists())
            self.assertEqual((queue / "queue.json").read_bytes(), before)

    def test_test_commands_require_godot_instead_of_silently_skipping(self):
        for args in (["test"], ["test", "--integration"]):
            with self.subTest(args=args):
                result = self.invoke(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("GODOT", result.stderr)

    def test_audit_does_not_follow_links_back_into_the_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            queue = Path(tmp)
            (queue / "queue.json").write_text("{}")
            (queue / "queue.lock").symlink_to(queue / "queue.json")
            result = self.invoke("experiment", "audit", tmp)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("symbolic links", result.stderr)
