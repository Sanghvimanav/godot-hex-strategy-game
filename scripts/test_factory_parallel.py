"""Exercise real admission and event dispatch against disposable tickets and locks."""
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import os
import json
import unittest
from unittest.mock import Mock, patch

import factory
import factory_dispatch as events
import factory_parallel as parallel
import factory_research as research


class Parallel(unittest.TestCase):
    def setUp(self):
        self.main = "a" * 40
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.issues = {}
        self.config = dict(active=True, event_dispatch=True, milestone_ticket=9,
                           independent=dict(preparations=[]), tickets=[])
        for n in (1, 2):
            self.add(n)
        self.enterContext(patch.object(factory, "gh", side_effect=self.gh))
        self.enterContext(patch.object(factory, "read_json", return_value=self.config))
        self.supply = self.enterContext(patch.object(parallel, "power", return_value="AC"))
        self.signal = self.enterContext(patch.object(events, "signal", return_value=1))
        self.prepare = self.enterContext(patch.object(events, "preflight"))
        self.launch = Mock()
        self.enterContext(patch.object(events, "claim_folder", return_value=self.root / "factory-events"))

    def add(self, n):
        issue = dict(number=n, title=f"Job {n}", body="scope", state="OPEN",
                     labels=[dict(name="ready-for-agent")], assignees=[],
                     blockedBy=dict(nodes=[], totalCount=0), closedByPullRequestsReferences=[])
        self.issues[n] = issue
        self.config["tickets"].append(dict(number=n, kind="engineering", scope="scope"))
        self.config["independent"]["preparations"].append(dict(
            number=n, paths=[f"ml/task_{n}.py"], ticket_sha256=research.ticket_digest(issue, n)))

    def gh(self, *args):
        if args[:2] == ("issue", "view"):
            return dict(state="OPEN") if args[2] == "9" else deepcopy(self.issues[int(args[2])])
        if args[:2] == ("pr", "list") or "matching-refs" in args[1]:
            return []
        if "commits/main" in args[1]:
            return self.main
        if "contents/docs/agents" in args[1]:
            return [dict(path="docs/agents/factory.json")]
        if args == ("api", "user"):
            return dict(login="Sanghvimanav")
        if "--paginate" in args:
            return [[]]
        self.fail(args)

    def experiment(self):
        issue = dict(self.issues[1], number=3)
        self.issues[3] = issue
        self.config["independent"].update(comparison=3, wake_comparison=True)
        self.config["tickets"].insert(0, dict(number=3, kind="experiment", scope="test",
            ticket_sha256=research.ticket_digest(issue, 3), comparison=[dict(record=dict(experiment_id="arm"))]))

    def snapshot(self):
        return factory.snapshot(dispatch=True)

    def tick(self, now=1):
        return events.tick(self.root, self.launch, now)

    def test_ordered_default_and_explicit_independence(self):
        self.issues[1]["labels"] = [dict(name="ready-for-human")]
        self.assertEqual(self.snapshot()["ticket"], 2)
        del self.config["independent"]
        self.assertEqual(self.snapshot()["task"], "hold")
        self.assertEqual(self.snapshot()["ticket"], 1)

    def test_disjoint_reviewed_ownership_and_ticket_identity(self):
        paths = self.config["independent"]["preparations"][1]["paths"]
        for path in ("ml/task_1.py", "ml/../secret.py", "scripts/factory.py", "/tmp/file"):
            paths[0] = path
            self.assertEqual(self.snapshot()["task"], "hold")
        paths[0] = "ml/task_2.py"
        self.issues[2]["body"] = "edited"
        self.assertEqual(self.snapshot()["task"], "hold")

    def test_blocked_and_dependency_held_tickets_get_one_request(self):
        self.issues[1]["labels"] = []
        self.issues[2]["blockedBy"] = dict(nodes=[dict(state="OPEN")], totalCount=1)
        with patch.object(events.subprocess, "run") as write:
            self.tick()
            self.signal.return_value = 2
            self.tick(50)
            self.tick(1000)
            self.launch.assert_not_called()
            write.assert_called_once()
            self.assertIn("#1, #2", write.call_args.kwargs["input"])
            self.issues[2]["blockedBy"]["nodes"][0]["state"] = "CLOSED"
            self.signal.return_value = 3
            self.tick(1050)
            self.launch.assert_called_once()
            self.assertEqual(self.launch.call_args.args[1]["ticket"], 2)

    def test_no_retry_after_uncertain_request(self):
        for issue in self.issues.values():
            issue["labels"] = []
        with patch.object(events.subprocess, "run", side_effect=TimeoutError) as write:
            with self.assertRaises(TimeoutError):
                self.tick()
            self.tick(40)
            write.assert_called_once()

    def test_battery_draft_then_ac_without_a_github_signal(self):
        self.supply.return_value = "battery"
        self.tick()
        self.assertCountEqual([c.args[0] for c in self.launch.call_args_list], ["prepare", "prepare"])
        self.assertEqual(self.tick(30), "idle")
        self.supply.return_value = "AC"
        self.tick(60)
        self.assertEqual(self.launch.call_count, 3)
        self.assertEqual(self.launch.call_args.args[0], "build")

    def test_concurrent_readers_and_single_exclusive_worker(self):
        self.experiment()
        barrier = threading.Barrier(3, timeout=4)
        def overlap(role, job, run, prepared):
            self.assertTrue((self.root / "hex-factory.lock").exists())
            self.assertEqual(self.tick(10), "busy")
            barrier.wait()
        self.launch.side_effect = overlap
        with patch.object(parallel, "measurement", return_value="AC"):
            self.tick()
            self.tick(30)
        self.assertCountEqual([c.args[0] for c in self.launch.call_args_list],
                              ["research", "prepare", "prepare"])
        self.assertFalse((self.root / "hex-factory.lock").exists())

    def test_drift_after_preflight_cancels_all_launches(self):
        self.prepare.side_effect = lambda *args: self.config.update(active=False)
        self.assertEqual(self.tick(), "busy")
        self.launch.assert_not_called()
        self.assertFalse(list(self.root.rglob("*.claim")))

    def test_creator_gate_and_receipt_failure_precede_every_draft(self):
        self.experiment()
        self.issues[3].update(state="CLOSED", stateReason="COMPLETED")
        for gate in ("creator-test", "evidence-gap", "freeze"):
            with patch.object(factory, "completion_gate", return_value=gate):
                self.assertEqual(self.snapshot()["task"], gate)
        with patch.object(events.subprocess, "run"):
            self.tick()
        self.launch.assert_not_called()

    def test_controller_stop_or_failed_measurement_blocks_drafts(self):
        self.experiment()
        with patch.object(research, "eligible", return_value=True), patch.object(
                research, "plans", return_value={"arm": {}}), patch.object(
                research, "authorize", side_effect=ValueError("stopped")):
            self.assertEqual(self.snapshot()["task"], "hold")
        state = dict(experiments={"arm": {}}, events=[dict(action="finish", failed=True, attempt="arm:1")])
        with patch.object(research, "eligible", return_value=True), patch.object(
                research, "plans", return_value={"arm": {}}), patch.object(
                research, "authorize", return_value=state), patch.object(
                parallel, "resource_blockers", return_value=[]), patch.object(
                parallel, "local_conditions"), patch.object(research, "verify_arm", return_value=dict(evidence=[])):
            self.assertEqual(self.snapshot()["task"], "hold")

    def test_real_permit_and_ledger_selection_on_battery(self):
        from test_factory_research import TicketCycle
        from research_resources import Conditions
        fixture = TicketCycle()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        with patch.object(parallel, "local_conditions", return_value=Conditions(True, True, False, True)):
            self.assertEqual(parallel.measurement(fixture.entry, fixture.issue, 7), "battery")
            fixture.issue["labels"] = []
            self.assertEqual(parallel.measurement(fixture.entry, fixture.issue, 7), "blocked")
            fixture.controller.pause("manual hold")
            self.assertEqual(parallel.measurement(fixture.entry, fixture.issue, 7), "hold")
        self.assertFalse(fixture.controller.read_snapshot()["experiments"])

    def test_reviewed_comparison_wakes_only_on_verified_ac(self):
        self.experiment()
        self.supply.return_value = "battery"
        with patch.object(parallel, "measurement", side_effect=lambda *a: self.supply.return_value):
            self.tick()
            self.assertEqual([c.args[0] for c in self.launch.call_args_list], ["prepare", "prepare"])
            self.supply.return_value = "AC"
            self.tick(31)
            self.assertEqual(self.launch.call_args.args[0], "research")
            self.assertEqual(self.launch.call_count, 3)

    def test_ineligible_comparison_does_not_consume_engineering_slot(self):
        self.experiment()
        with patch.object(parallel, "measurement", return_value="blocked"):
            self.assertEqual(self.snapshot()["ticket"], 1)

    def test_owner_review_and_pending_checks_do_not_starve_other_tickets(self):
        import test_merge_gate
        f = test_merge_gate.MergeGate()
        with patch.object(factory, "read_json", side_effect=lambda *a: dict(active=True, tickets=[f.entry])):
            f.setUp()
        f.pr["files"][0]["path"] = "ml/task_1.py"
        self.issues[1]["closedByPullRequestsReferences"] = [dict(number=2)]
        self.issues[1]["url"] = "ticket"
        def read(*args):
            if args[:3] == ("pr", "list", "-R") and "factory/1" in args:
                return [dict(number=2)]
            if "compare/" in args[1] and f.pr["baseRefOid"] == "old":
                return dict(status="diverged")
            if args[:2] == ("pr", "view") or "compare/" in args[1] or "--paginate" in args:
                return f.gh(*args)
            return self.gh(*args)
        with patch.object(factory, "gh", side_effect=read):
            self.assertEqual(self.snapshot()["task"], "independent-review-for-owner")
            f.comments.append(f.comment)
            self.assertEqual(self.snapshot()["ticket"], 2)
            f.comments.clear()
            f.pr["statusCheckRollup"][0].update(status="IN_PROGRESS", conclusion=None)
            self.assertEqual(self.snapshot()["ticket"], 2)
            f.pr["files"][0]["path"] = "ml/task_2.py"
            self.assertEqual(self.snapshot()["task"], "hold")
            f.pr["baseRefOid"] = "old"
            self.assertEqual(self.snapshot()["task"], "hold")


    def test_interrupted_claim_cannot_starve_sibling_or_be_reused(self):
        self.tick()
        self.tick(1000)
        self.assertEqual([(c.args[0], c.args[1]["ticket"]) for c in self.launch.call_args_list
                          if c.args[0] == "build"], [("build", 1), ("build", 2)])
        with patch.object(events.subprocess, "run") as write:
            self.tick(2000)
            write.assert_called_once()

    def test_running_worker_can_recheck_its_own_admission(self):
        def recheck(role, item, run, prepared):
            if role == "build":
                with patch.dict(os.environ, HEX_CURRENT_CLAIM=str(run / "build.claim")):
                    self.assertEqual(self.snapshot()["ticket"], 1)
        self.launch.side_effect = recheck
        self.tick()
        self.assertEqual(self.snapshot()["ticket"], 2)

    def test_closed_ticket_drift_blocks_sibling_despite_merged_delivery(self):
        self.issues[2].update(state="CLOSED", stateReason="COMPLETED", body="edited")
        with patch.object(factory, "completion_gate", return_value=None):
            self.assertEqual(self.snapshot()["task"], "hold")

    def test_delivery_hold_requests_owner_once(self):
        self.issues[2].update(state="CLOSED", stateReason="COMPLETED")
        with patch.object(factory, "completion_gate", return_value="hold"), patch.object(
                events.subprocess, "run") as write:
            self.tick()
            self.tick(1000)
            write.assert_called_once()
            self.launch.assert_not_called()

    def test_no_draft_queued_past_admission(self):
        self.add(4)
        self.experiment()
        with patch.object(parallel, "measurement", return_value="AC"):
            self.tick()
            self.assertEqual(self.launch.call_count, 3)
        with patch.object(parallel, "measurement", return_value="hold"), patch.object(
                events.subprocess, "run"):
            self.tick(1000)
            self.assertEqual(self.launch.call_count, 3)


class PreparationRunner(unittest.TestCase):
    def test_runner_rechecks_power_and_paths(self):
        import factory_runner as runner
        spec = dict(base="a"*40, paths=["ml/task.py"])
        with patch.dict(os.environ, HEX_PREPARATION=json.dumps(spec)), patch.object(
                runner.subprocess, "check_output") as read:
            read.return_value = "Now drawing from 'Battery Power'\n"
            with self.assertRaisesRegex(ValueError, "AC power"):
                runner.check_preparation(Path.cwd())
            read.assert_called_once()
            read.side_effect = ["Now drawing from 'AC Power'\n", b" M scripts/ai"]
            with self.assertRaisesRegex(ValueError, "clean"):
                runner.check_preparation(Path.cwd())
            for row in ("", ":000000 100644 000 a00 A\tml/other.py",
                        ":000000 120000 000 a00 A\tml/task.py"):
                read.side_effect = ["Now drawing from 'AC Power'\n", b"", row]
                with self.assertRaises(ValueError):
                    runner.check_preparation(Path.cwd())
            read.side_effect = ["Now drawing from 'AC Power'\n", b"", ":000000 100644 000 a00 A\tml/task.py"]
            runner.check_preparation(Path.cwd())
