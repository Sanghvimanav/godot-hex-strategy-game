"""Exercise the Mac check launcher against disposable Git fixtures."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.make_checkout()

    def make_checkout(self, prefix="test"):
        temp = tempfile.TemporaryDirectory(prefix=prefix)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.work = self.root / "test worktree"
        self.runner = self.root / "scripts/fixture_runner.py"
        self.runner.parent.mkdir()
        shutil.copy(Path(__file__).with_name("factory_runner.py"), self.runner.parent)
        # Both invocations share this fixture's lock, even across linked worktrees.
        self.runner.write_text("""from pathlib import Path
import factory_runner

factory_runner.LOCK = Path(__file__).with_name("runner.lock")
raise SystemExit(factory_runner.main())
""")
        ai = self.root / "scripts/ai"
        ai.write_text("""#!/bin/sh
set -eu
pwd
echo "$@"
command -v git
godot
echo "$PYTHON"
exit 17
""")
        ai.chmod(0o755)
        self.godot = self.root / "Engine"
        self.godot.write_text("#!/bin/sh\necho engine\n")
        self.godot.chmod(0o755)
        self.python = self.root / ".git/hex-factory-env/bin/python"
        self.git("init", "-q")
        self.python.parent.mkdir(parents=True)
        self.python.symlink_to(sys.executable)
        self.git("add", "scripts")
        self.git("-c", "user.name=test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture")
        self.git("worktree", "add", "-q", "--detach", self.work)

    def git(self, *args):
        subprocess.run(
            ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
            cwd=self.root, check=True,
            env={"PATH": "/usr/bin:/bin", "HOME": str(self.root), "TMPDIR": str(self.root),
                 "GIT_CONFIG_NOSYSTEM": "1"},
        )

    def invoke(self, *args, work=None):
        return subprocess.run(
            [sys.executable, "-B", self.runner, "--worktree", work or self.work, *args],
            env=dict(os.environ, PYTHON="/missing", GODOT=str(self.godot), GIT_DIR="/missing"),
            text=True, capture_output=True, timeout=15,
        )

    def test_runs_selected_checks_with_pinned_tools_and_returns_their_status(self):
        for args in (["doctor"], ["test"], ["test", "--integration"]):
            result = self.invoke(*args)
            self.assertEqual(result.returncode, 17, result.stderr)
            self.assertEqual(result.stdout.splitlines(), [
                str(self.work), " ".join(args), "/usr/bin/git", "engine", str(self.python),
            ])

    def test_python_can_launch_script_from_application_support(self):
        self.make_checkout("Application Support ")
        ai = self.work / "scripts/ai"
        ai.write_text("""#!/bin/sh
set -eu
echo "#!$PYTHON" > engine
echo 'print(42)' >> engine
chmod +x engine
./engine
""")
        result = self.invoke("test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "42")

    def test_rejects_primary_checkout_and_non_check_commands(self):
        for args, work in ((["doctor"], self.root), (["train-local"], self.work),
                           (["doctor", "--integration"], self.work)):
            result = self.invoke(*args, work=work)
            self.assertNotIn("engine", result.stdout)
            self.assertNotEqual(result.returncode, 0)

    def test_nested_run_is_busy_then_failure_releases_lock(self):
        other = self.root / "other"
        self.git("worktree", "add", "-q", "--detach", other)
        ai = self.work / "scripts/ai"
        ai.write_text(f'#!/bin/sh\n"$PYTHON" "{self.runner}" --worktree "{other}" doctor\n')
        nested = self.invoke("test")
        self.assertEqual(nested.returncode, 75, nested.stderr)
        self.assertIn(str(self.runner.with_name("runner.lock")), nested.stderr)
        self.assertNotIn("engine", nested.stdout)
        self.assertEqual(self.invoke("doctor", work=other).returncode, 17)

    def test_does_not_follow_launcher_outside_worktree(self):
        launcher = self.work / "scripts/ai"
        launcher.unlink()
        launcher.symlink_to(self.root / "scripts/ai")
        result = self.invoke("doctor")
        self.assertNotIn("engine", result.stdout)
        self.assertNotEqual(result.returncode, 0)
