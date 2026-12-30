"""Real controller journal and iteration, synthetic Arena and ticket service."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import factory
import factory_research as bridge

sys.path.insert(0, str(bridge.ROOT / "ml/tests"))
from test_research_iteration import Fixture, pair
from research_resources import Admission, Request, Conditions


class Arena(Fixture):
    def report(self, exp):
        if exp not in self.runs:
            return dict(record=dict(status="planned"))
        return super().report(exp)

    def execute(self, exp, **kwargs):
        plan = self.status()["experiments"][exp]["plan"]
        admission = Admission(self.root, probe=lambda: Conditions(True, False, True, True))
        admission.reserve(Request(exp, exp+":1", 3000, 16, 0))
        self.measure([plan])
        admission.finish(exp+":1", seconds=5, games=16)


class TicketCycle(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.controller = Arena(Path(temp.name).resolve())
        self.controller.runs = {}
        self.controller.start("isolated test")
        proposal_entry = dict(number=8, kind="experiment", scope="paired probe", comparison=list(pair()))
        self.proposal = dict(milestone_ticket=7, entry=proposal_entry)
        self.issue = dict(number=8, title="Matched probe", body="Test both factions.", url="test",
                          state="OPEN", stateReason=None, assignees=[],
                          labels=[dict(name="ready-for-agent")], blockedBy=dict(nodes=[], totalCount=0),
                          closedByPullRequestsReferences=[])
        self.comments = []
        self.permit = self.controller.root / "factory-approval.json"
        for mock in [patch.object(bridge, "Controller", return_value=self.controller),
                     patch.object(factory, "gh", side_effect=self.gh),
                     patch.object(factory.subprocess, "check_output", side_effect=lambda *a, **k: json.dumps(self.config)),
                     patch.object(bridge.subprocess, "run", side_effect=self.write)]:
            mock.start()
            self.addCleanup(mock.stop)
        self.entry = bridge.draft(self.proposal)["entry"]
        self.config = dict(active=True, milestone_ticket=7, tickets=[self.entry])
        self.approve()

    def approve(self, hours=3):
        self.permit.write_text(json.dumps(dict(scope="factory-development",
            expires_at=(datetime.now(timezone.utc)+timedelta(hours=hours)).isoformat(),
            bindings={"8":bridge.binding(7, self.entry)})))
        self.permit.chmod(0o600)

    def gh(self, *args):
        if args[0] == "api":
            if args[1] == "user":
                return {"login": "Sanghvimanav"}
            if "issues/comments?since=" in args[-1]:
                return [[]]
            if "--paginate" in args:
                return [self.comments]
            if "commits/main" in args[1]:
                return "base"
            return [dict(path="docs/agents/factory.json")]
        if args[2] == "7":
            return dict(number=7, state="OPEN")
        return {k:self.issue[k] for k in args[-1].split(",")}

    def write(self, cmd, **kwargs):
        if cmd[2] == "comment":
            self.comments.append(dict(user=dict(login="Sanghvimanav"), body=kwargs["input"]))
        elif cmd[2] == "close":
            self.issue.update(state="CLOSED", stateReason="COMPLETED")
        else:
            self.fail(cmd)

    def test_draft_binds_exact_ticket_without_changing_proposal(self):
        proposal = self.proposal
        approved = bridge.draft(proposal)
        self.assertNotIn("ticket_sha256", proposal["entry"])
        self.assertEqual(len(approved["entry"]["ticket_sha256"]), 64)
        self.issue["body"] += "\n"
        self.assertNotEqual(bridge.draft(proposal)["binding"], approved["binding"])
        self.assertFalse(self.controller.status()["experiments"])
        self.assertFalse(self.comments)

    def test_draft_rejects_wrong_or_incomplete_response(self):
        for change in (dict(number=9), dict(body=None), dict(title=None)):
            with self.subTest(change=change), patch.dict(self.issue, change):
                with self.assertRaises(ValueError):
                    bridge.draft(self.proposal)

    def test_unapproved_ticket_changes_stop_before_queue(self):
        for field, value in (("number", 9), ("title", "Another probe"), ("body", "")):
            with self.subTest(field=field), patch.dict(self.issue, {field: value}):
                self.assertEqual(bridge.cycle("run")["task"], "hold")
        del self.entry["ticket_sha256"]
        self.assertEqual(bridge.cycle("preview")["task"], "hold")
        self.assertFalse(self.controller.status()["experiments"])

    def test_preview_and_pause(self):
        self.controller.pause("test")
        before = self.controller.history.read_bytes()
        self.assertEqual(bridge.cycle("preview")["task"], "preview")
        with self.assertRaises(ValueError):
            bridge.cycle("run")
        self.assertEqual(before, self.controller.history.read_bytes())

    def test_permission(self):
        self.approve(-1)
        with self.assertRaises(ValueError):
            bridge.cycle("run")
        self.approve()
        self.entry["scope"] = "changed"
        with self.assertRaises(ValueError):
            bridge.cycle("run")
        self.assertFalse(self.controller.status()["experiments"])

    def test_blocked(self):
        self.issue["blockedBy"]["totalCount"] = 1
        self.assertEqual(bridge.cycle("run")["task"], "hold")
        self.assertFalse(self.controller.status()["experiments"])

    def review(self):
        result = bridge.cycle("run")
        self.assertEqual(result["task"], "review")
        return dict(trial=result["trial"], replays={}, regression_review="Passed",
                    tradeoffs="PRIVATE review", findings=[])

    def test_edit_during_closure_invalidates_delivery(self):
        review = self.review()

        def edit(cmd, **kwargs):
            self.write(cmd, **kwargs)
            if cmd[2] == "close":
                self.issue["body"] += " New objective."

        with patch.object(bridge.subprocess, "run", side_effect=edit), self.assertRaises(ValueError):
            bridge.cycle("finish", review)
        self.assertEqual(factory.snapshot()["task"], "evidence-gap")
        self.assertEqual(factory.snapshot("plan")["task"], "evidence-gap")

    def test_second_approved_draft_cannot_resume_or_finish_first_measurement(self):
        with patch.dict(self.issue, body="Different objective"):
            revised = bridge.draft(self.proposal)["entry"]
        review = self.review()
        history = self.controller.history.read_bytes()
        self.issue["body"] = "Different objective"
        self.entry = revised
        self.config["tickets"] = [revised]
        self.approve()
        for action in ("run", "finish"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                bridge.cycle(action, review)
        self.assertEqual(history, self.controller.history.read_bytes())
        self.assertFalse(self.comments)
        self.assertEqual(self.issue["state"], "OPEN")

    def test_replacing_approved_title_cannot_reuse_old_receipt(self):
        with patch.dict(self.issue, title="Different objective"):
            revised = bridge.draft(self.proposal)["entry"]
        self.assertEqual(bridge.cycle("finish", self.review())["task"], "delivered")
        self.issue["title"] = "Different objective"
        self.config["tickets"] = [revised]
        self.assertEqual(factory.snapshot()["task"], "evidence-gap")

    def test_delivery_after_lost_response(self):
        review = self.review()

        def lost(cmd, **kwargs):
            self.write(cmd, **kwargs)
            raise TimeoutError
        with patch.object(bridge.subprocess, "run", side_effect=lost), self.assertRaises(TimeoutError):
            bridge.cycle("finish", review)
        self.assertEqual(bridge.cycle("run")["task"], "delivered")
        self.assertEqual(len(self.comments), 1)
        for value in ("PRIVATE", "game_id", "replays", "history", str(self.controller.root)):
            self.assertNotIn(value, self.comments[0]["body"])
        self.assertEqual(factory.snapshot()["task"], "complete")
        self.assertEqual(factory.snapshot("plan")["task"], "plan")
        self.assertEqual(sum(e["action"] == "reserve" for e in self.controller.status()["events"]), 2)
        self.comments.clear()
        self.assertEqual(factory.snapshot()["task"], "evidence-gap")

    def test_draft_is_read_only_and_rejects_mismatch(self):
        proposal = dict(milestone_ticket=7, entry=self.entry)
        self.assertEqual(bridge.draft(proposal)["binding"], bridge.cycle("preview")["binding"])
        self.entry["comparison"][0]["record"]["frozen_conditions"]["seeds"].reverse()
        with self.assertRaises(ValueError):
            bridge.draft(proposal)
        self.assertFalse(self.controller.status()["experiments"])

    def test_interrupted_reservation_does_not_relaunch(self):
        control, trial = self.entry["comparison"]
        for plan in (control, trial):
            self.controller.queue(plan, bridge.queue_reason(self.entry))
        exp = control["record"]["experiment_id"]
        admission = Admission(self.controller.root, probe=lambda: Conditions(True, False, True, True))
        admission.reserve(Request(exp, exp+":1", 3000, 16, 0))
        with self.assertRaises(ValueError):
            bridge.cycle("run")
        self.assertFalse(self.controller.runs)
        self.assertFalse(self.comments)
