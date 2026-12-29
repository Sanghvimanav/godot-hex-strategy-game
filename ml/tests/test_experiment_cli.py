"""Issue workflow using synthetic private inputs and a real temporary controller."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))

import learning_plan
from research_controller import Controller
from research_learning import Training
from research_resources import Conditions


def idle():
    return Conditions(True, False, True, True)


class ExperimentCLI(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.plan = self.root / "plans/226-v1.json"
        self.plan.parent.mkdir()
        self.revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        self.record = json.loads((ROOT / "docs/ai/research-plan.json").read_text())["record"]
        self.record["hypothesis"] = "private-example"
        self.source = hashlib.sha256(b"example").hexdigest()
        self.registry = dict(datasets=[dict(source_id="defense-dev-v1", pool="development", seeds=[920012])])
        self.record["frozen_conditions"].update(
            code_revision="git:" + self.revision, generation=2, phase="calibration",
            budget=dict(games=2, compute_seconds=90),
            issue_plan=dict(issue=226, version=1, recipe="diagnostic-v1", registry=self.registry,
                            inputs={"defense-dev-v1": self.source}))
        self.save()

    def save(self):
        self.plan.write_text(json.dumps(self.record))

    def cli(self, command, code=0):
        result = subprocess.run([ROOT / "scripts/ai", "experiment", command, "--issue", "226",
                                 "--root", self.root], cwd=ROOT, text=True, capture_output=True,
                                env={**os.environ, "PYTHON": sys.executable})
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        for secret in ("private-example", self.source, str(self.root)):
            self.assertNotIn(secret, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_read_only_plan_and_validation(self):
        plan = self.cli("plan")
        self.assertEqual(plan["revision"], self.revision)
        self.assertEqual(plan["recipe"], "diagnostic-v1")
        self.assertEqual(plan["inputs"], [{"source": "defense-dev-v1", "split": "familiar_evaluation",
                                           "seeds": [920012]}])
        self.assertEqual(self.cli("validate", 1)["missing"], ["defense-dev-v1"])
        self.assertEqual(list(self.root.iterdir()), [self.plan.parent])
        (self.root / "inputs").mkdir()
        (self.root / "inputs" / self.source).write_bytes(b"example")
        self.assertTrue(self.cli("validate")["valid"])

    def prepare(self):
        Controller(self.root).start("fixture")
        (self.root / "inputs").mkdir()
        (self.root / "inputs" / self.source).write_bytes(b"example")

    def approve(self, **changes):
        approval = dict(scope="v2-training", records=[self.record], registry=self.registry,
                        expires_at="2026-12-26T00:00:00Z")
        (self.root / "v2-approval.json").write_text(json.dumps({**approval, **changes}))

    def dispatch(self):
        program = """
from datetime import datetime, timezone
import sys
from experiment_cli import main
from research_resources import Conditions
sys.exit(main(sys.argv[1:], probe=lambda: Conditions(True, False, True, True),
              clock=lambda: datetime(2026,12,25,22,tzinfo=timezone.utc)))
"""
        return subprocess.run([sys.executable, "-c", program, "run", "--issue", "226", "--root", self.root],
                              cwd=ROOT / "hex-strategy-game/tools", capture_output=True, text=True)

    def test_run_requires_exact_unexpired_authority(self):
        self.prepare()
        self.assertEqual(self.dispatch().returncode, 1)
        for changes in [dict(expires_at="2026-12-25T22:00:59Z"), dict(scope="campaign"),
                        dict(records=[]), dict(registry={"datasets": []})]:
            self.approve(**changes)
            self.assertEqual(self.dispatch().returncode, 1)
        self.approve()
        self.record["frozen_conditions"]["budget"]["games"] = 3
        self.save()
        self.assertEqual(self.dispatch().returncode, 1)
        self.assertEqual(Training(self.root, probe=idle).report()["seconds"]["reserved"], 0)

    def test_concurrent_run_has_one_winner(self):
        self.prepare()
        self.approve()
        with ThreadPoolExecutor(2) as pool:
            calls = [pool.submit(self.dispatch) for _ in range(2)]
        results = [call.result() for call in calls]
        self.assertEqual(sorted(r.returncode for r in results), [0, 1], results)
        self.assertEqual(self.dispatch().returncode, 1)
        self.assertEqual(Training(self.root, probe=idle).report()["seconds"]["reserved"], 90)

    def test_interrupted_report_after_restart_is_read_only(self):
        self.prepare()
        self.approve()
        self.assertEqual(self.cli("status")["status"], "planned")
        attempt = json.loads(self.dispatch().stdout)["attempt"]
        self.assertEqual(self.cli("status")["status"], "running")
        worker = Training(self.root, probe=idle, clock=lambda: datetime(2026, 12, 25, 22, tzinfo=timezone.utc))
        worker.settle(attempt, seconds=17, games=1, checkpoint=None, interrupted=True)
        before = (self.root / "queue.json").read_bytes()
        report = self.cli("report")
        self.assertEqual((report["status"], report["games"], report["seconds"]), ("interrupted", 1, 17))
        self.assertEqual(report["next_action"], "review_interruption")
        self.assertEqual(self.dispatch().returncode, 1)
        self.assertEqual((self.root / "queue.json").read_bytes(), before)
        Controller(self.root).rebuild()
        self.assertEqual(self.cli("report"), report)

    def test_ambiguous_or_incompatible_plan_cannot_dispatch(self):
        self.prepare()
        self.approve()
        second = self.plan.with_name("226-v2.json")
        second.write_bytes(self.plan.read_bytes())
        self.cli("plan", 1)
        self.assertEqual(self.dispatch().returncode, 1)
        second.unlink()
        self.record["frozen_conditions"]["seeds"] = [1234]
        self.save()
        self.approve()
        self.cli("validate", 1)
        self.assertEqual(self.dispatch().returncode, 1)

    def test_report_includes_verified_question_decision_without_private_notes(self):
        self.prepare()
        self.record["frozen_conditions"]["representation"] = dict(question_id="R04")
        self.save()
        self.approve()
        attempt = json.loads(self.dispatch().stdout)["attempt"]
        digest = hashlib.sha256(b"trained").hexdigest()
        (self.root / "checkpoints").mkdir()
        (self.root / "checkpoints" / digest).write_bytes(b"trained")
        worker = Training(self.root, probe=idle, clock=lambda: datetime(2026, 12, 25, 22, tzinfo=timezone.utc))
        worker.settle(attempt, seconds=31, games=2, checkpoint=digest)
        self.record.update(status="in_progress", evidence_quality="recorded_summary",
                           question_history=[dict(date="2026-12-25", status="Negative",
                                                  reason="private-example", next_action="private-example")],
                           measurements=[dict(measurement_id="summary", recorded_at="2026-12-25T22:25:00Z",
                                              raw_metrics=dict(learning=dict(checkpoint=digest, sentinel_score=0.4)))])
        (self.root / "records").mkdir()
        path = self.root / "records" / (self.record["experiment_id"] + ".json")
        path.write_text(json.dumps(self.record))
        report = self.cli("report")
        self.assertEqual((report["decision"], report["score"]), ("Negative", 0.4))
        (self.root / "checkpoints" / digest).write_bytes(b"changed")
        self.assertIsNone(self.cli("report")["decision"])

    def test_duplicate_nested_keys_never_authorize_dispatch(self):
        self.prepare()
        self.approve()
        for path in (self.plan, self.root / "v2-approval.json"):
            with self.subTest(file=path.name):
                original = path.read_text()
                path.write_text(original.replace('"issue": 226', '"issue": 225, "issue": 226'))
                if path == self.plan:
                    self.cli("validate", 1)
                self.assertEqual(self.dispatch().returncode, 1)
                path.write_text(original)
        self.assertEqual(Training(self.root, probe=idle).report()["seconds"]["reserved"], 0)

    def training_plan(self, data):
        self.record["data_sources"].append(dict(source_id="practice", role="self_play_training"))
        self.record["pipeline"]["training_source_ids"] = ["practice"]
        self.registry["datasets"].append(dict(source_id="practice", pool="development",
                                              training=True, seeds=[920011]))
        frozen = self.record["frozen_conditions"]
        frozen["phase"] = "training"
        spec = frozen["issue_plan"]
        spec["inputs"]["practice"] = data
        spec["recipe"] = "c0-v1"
        request = dict(learning_plan.C0, revision=self.revision, data_sha256=data, split_sha256=self.source)
        spec["snapshot"] = learning_plan.resolve(request)
        return spec

    def test_training_cannot_reuse_evaluation_bytes_under_distinct_seeds(self):
        self.prepare()
        self.training_plan(self.source)
        self.save()
        self.approve()
        self.cli("validate", 1)
        self.assertEqual(self.dispatch().returncode, 1)
        self.assertEqual(Training(self.root, probe=idle).report()["seconds"]["reserved"], 0)

    def test_training_reserves_only_a_bound_c0_snapshot(self):
        self.prepare()
        data = hashlib.sha256(b"rows").hexdigest()
        (self.root / "inputs" / data).write_bytes(b"rows")
        self.training_plan(data)
        self.save()
        self.approve()
        plan = self.cli("validate")
        self.assertEqual(plan["recipe"], "c0-v1")
        self.assertEqual(plan["settings"]["seeds"], [225, 226, 227, 228, 229])
        self.assertEqual(self.dispatch().returncode, 0)

    def test_unbound_training_alias_or_snapshot_is_rejected_even_if_approved(self):
        self.prepare()
        data = hashlib.sha256(b"rows").hexdigest()
        (self.root / "inputs" / data).write_bytes(b"rows")
        spec = self.training_plan(data)
        snapshot = spec["snapshot"]
        for change in (dict(recipe="unknown"), dict(recipe="C0-v1"),
                       dict(snapshot=None), dict(snapshot=dict(snapshot, content_sha256="0"*64)),
                       dict(snapshot=dict(snapshot, settings=dict(snapshot["settings"], steps=201))),
                       *(dict(snapshot=learning_plan.resolve(snapshot["request"] | change))
                         for change in (dict(revision="a"*40), dict(data_sha256="b"*64),
                                        dict(split_sha256="c"*64)))):
            with self.subTest(change=change):
                self.record["frozen_conditions"]["issue_plan"] = spec | change
                self.save()
                self.approve()
                self.cli("validate", 1)
                self.assertEqual(self.dispatch().returncode, 1)
        self.assertEqual(Training(self.root, probe=idle).report()["seconds"]["reserved"], 0)
