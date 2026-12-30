"""Exercise the offline rehearsal through its CLI and saved fixtures."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class LearningRehearsal(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def invoke(self, *args):
        return subprocess.run([sys.executable, "-B", Path(__file__).with_name("factory_learning.py"),
                               "--root", self.root, *args], text=True, capture_output=True)

    def run_fixture(self, *args):
        result = self.invoke(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_child_learns_from_paired_self_play_then_faces_a_fixed_reference(self):
        report = self.run_fixture("--stop-after", "1")
        self.assertEqual(report["mode"], "offline_fixture")
        self.assertEqual(report["status"], "stopped")
        first, = report["lineage"]
        self.assertEqual((first["parent_score"], first["child_score"]), (.5, .625))
        self.assertEqual(first["changed_decisions"], 1)
        state = json.loads((self.root / "learning.json").read_text())
        step, = state["steps"]
        self.assertEqual(step["model"]["weights"], [1, 0])
        self.assertEqual([r["terminal"] for r in step["training"]], [1, -1, -1, 1])
        self.assertEqual({r["faction"] for r in step["training"]}, {"terran", "zerg"})
        self.assertEqual({r["seed"] for r in step["training"]}, {920101})
        self.assertEqual({r["seed"] for r in step["evaluation"]}, {920201, 920202})

    def test_restart_appends_one_child_and_settles_each_charge_once(self):
        first = self.run_fixture("--stop-after", "1")
        self.assertEqual((first["charged_units"], first["generations"]), (2, 1))
        path = self.root / "learning.json"
        saved = json.loads(path.read_text())["steps"][0]
        final = self.run_fixture()
        self.assertEqual((final["charged_units"], final["generations"], final["incremental_usd"]), (4, 2, 0))
        self.assertEqual((final["status"], final["champion"]), ("human_test_hold", "handwritten"))
        one, two = final["lineage"]
        self.assertEqual(one["checkpoint"], two["parent"])
        self.assertEqual((two["parent_score"], two["child_score"]), (.625, .75))
        before, after = json.loads(path.read_text())["steps"]
        self.assertEqual(before, saved)
        self.assertEqual(after["model"]["weights"], [1, 1])
        self.assertEqual({r["seed"] for r in after["training"]}, {920102, 920103})
        self.assertEqual([r["terminal"] for r in after["training"][:4]], [0] * 4)
        stamp = path.stat().st_mtime_ns
        for args in [(), ("--stop-after", "1")]:
            self.assertEqual(self.run_fixture(*args), final)
            self.assertEqual(path.stat().st_mtime_ns, stamp)
        for forbidden in ("weights", "action", "seed", "signal", str(self.root)):
            self.assertNotIn(forbidden, json.dumps(final))

    def test_unrelated_roots_tampering_and_links_fail_without_echoing_data(self):
        path = self.root / "learning.json"
        self.run_fixture("--stop-after", "1")
        private = self.root / "journal.jsonl"
        private.write_text("private-sentinel")
        self.assertNotEqual(self.invoke().returncode, 0)
        private.unlink()
        data = json.loads(path.read_text())
        data["steps"][0]["model"]["weights"] = ["private-sentinel"]
        path.write_text(json.dumps(data))
        rejected = self.invoke()
        self.assertNotEqual(rejected.returncode, 0)
        self.assertNotIn("private-sentinel", rejected.stderr + rejected.stdout)
        self.assertNotIn(str(self.root), rejected.stderr + rejected.stdout)
        self.assertEqual(json.loads(path.read_text()), data)
        with tempfile.TemporaryDirectory() as other:
            self.root = Path(other)
            (self.root / "learning.json").symlink_to(path)
            self.assertNotEqual(self.invoke().returncode, 0)
            self.assertEqual(json.loads(path.read_text()), data)

    def test_torn_stage_after_first_commit_is_never_counted(self):
        self.run_fixture("--stop-after", "1")
        (self.root / ".learning.pending").write_text('{"steps":[')
        result = self.run_fixture()
        self.assertEqual((result["charged_units"], result["fixture_games"]), (4, 22))

    def test_rehashed_foreign_summary_cannot_be_published(self):
        import hashlib
        self.run_fixture()
        path = self.root / "learning.json"
        data = json.loads(path.read_text())
        data["steps"][-1]["summary"]["untrusted"] = "private-sentinel"
        data["digest"] = hashlib.sha256(json.dumps(data["steps"], sort_keys=True).encode()).hexdigest()
        path.write_text(json.dumps(data))
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("private-sentinel", result.stdout + result.stderr)
