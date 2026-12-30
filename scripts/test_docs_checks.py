"""Check scope selection against real committed changes."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class DocumentationChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "main"
        self.root.mkdir()
        self.main = self.root
        self.tools = self.main / "scripts"
        self.tools.mkdir()
        for name in ("docs_checks.py", "factory_runner.py"):
            shutil.copy(Path(__file__).with_name(name), self.tools)
        self.guide = self.root / "docs/ai/offline-match.md"
        self.guide.parent.mkdir(parents=True)
        self.guide.write_text("Before\n")
        self.git("init", "-q")
        self.base = self.commit()
        work = self.root.parent / "work"
        self.git("worktree", "add", "-q", "--detach", work)
        self.root = work
        self.guide = work / "docs/ai/offline-match.md"

    def git(self, *args):
        return subprocess.check_output(["/usr/bin/git", "-c", "core.hooksPath=/dev/null",
            "-c", "user.name=test", "-c", "user.email=test@example.org",
            "-c", "commit.gpgsign=false", *args], cwd=self.root, text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def check(self, head, *, success=True):
        result = subprocess.run([sys.executable, "-B", self.tools / "docs_checks.py",
                                 self.base, head, "--worktree", self.root],
                                cwd=self.main, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout.strip()

    def test_final_diff_includes_earlier_commits(self):
        self.assertEqual(self.check(self.base), "full")
        (self.root / "code.py").write_text("pass\n")
        self.commit()
        self.guide.write_text("After\n")
        self.assertEqual(self.check(self.commit()), "full")

    def test_links_and_clean_revision(self):
        self.guide.write_text("[Go](mistake-review.md#heading)\n")
        self.check(self.commit(), success=False)
        self.guide.with_name("mistake-review.md").write_text("# Heading\n")
        head = self.commit()
        self.assertEqual(self.check(head), "docs")
        self.guide.write_text("dirty")
        self.check(head, success=False)
        self.guide.write_text("Trailing space \n")
        self.check(self.commit(), success=False)

    def test_non_regular_or_removed_guides_require_full(self):
        self.guide.unlink()
        self.assertEqual(self.check(self.commit()), "full")
        self.guide.symlink_to("target")
        self.assertEqual(self.check(self.commit()), "full")

    def test_primary_checkout_rejected(self):
        self.root = self.main
        self.check(self.base, success=False)

    def test_research_policy_is_never_a_guide(self):
        self.guide.with_name("research-campaign.md").write_text("Policy")
        self.assertEqual(self.check(self.commit()), "full")

    def test_configuration_is_never_prose(self):
        (self.root / "docs/ai/research-plan.json").write_text("{}")
        self.assertEqual(self.check(self.commit()), "full")
