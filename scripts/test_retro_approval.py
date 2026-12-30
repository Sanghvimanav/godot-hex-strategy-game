import json
import unittest
from unittest.mock import patch

import factory


class RetroApproval(unittest.TestCase):
    def setUp(self):
        self.config = dict(active=True, milestone_ticket=10, tickets=[
            dict(number=1, kind="engineering", scope="approved work", delivery_exception="owner verified")])
        self.marker = "<!-- hex-retro:10:2026-12-30 -->"
        self.path = "ml/tests/test_retro_order.py"
        self.ticket = dict(number=11, state="OPEN", stateReason=None, url="ticket",
                           author=dict(login="Sanghvimanav"), title="Cover order handling",
                           body="<!-- hex-proposal:10:order -->\nTest the public interface",
                           labels=[dict(name="ready-for-agent")], assignees=[],
                           blockedBy=dict(totalCount=0, nodes=[]), closedByPullRequestsReferences=[])
        self.parent = "OPEN"
        self.pr = None
        self.report = dict(user=dict(login="Sanghvimanav"), body=self.marker+"\n"+self.line())

    def line(self, category="test", path=None):
        return factory.approval_line(self.marker, self.ticket, "development", category, path or self.path)

    def gh(self, *args):
        if args[0] == "api":
            if args[1] == "graphql":
                return dict(data=dict(repository=dict(pullRequest=dict(reviewRequests=dict(totalCount=0),
                    reviewThreads=dict(totalCount=0, nodes=[])))))
            if "--paginate" in args:
                if "issues/10/comments" not in args[-1]:
                    return [[]]
                return [[self.report]]
            if "commits/main" in args[1]:
                return "base"
            if "matching-refs" in args[1]:
                return []
            if "compare/" in args[1]:
                return dict(status="ahead")
            return [dict(path="docs/agents/factory.json")]
        if args[:2] == ("pr", "list"):
            return [] if not self.pr else [dict(number=12)]
        if args[:2] == ("pr", "view"):
            return self.pr
        return {"1":dict(number=1, state="CLOSED", stateReason="COMPLETED"),
                "10":dict(number=10, state=self.parent), "11":self.ticket}[args[2]]

    def run_task(self, task="work"):
        with patch.object(factory, "gh", side_effect=self.gh), patch.object(
                factory.subprocess, "check_output", return_value=json.dumps(self.config)):
            return factory.snapshot(task)

    def test_plan_waits_for_outstanding_retro_even_if_pickup_disabled(self):
        self.config["retro_auto_approval"] = False
        self.ticket["labels"] = []
        plan = self.run_task("plan")
        self.assertEqual((plan["task"], plan.get("ticket")), ("waiting", 11))
        self.ticket.update(state="CLOSED", stateReason="NOT_PLANNED")
        self.assertEqual(self.run_task("plan")["task"], "plan")

    def test_pickup_and_revocation(self):
        result = self.run_task()
        self.assertEqual((result["task"], result["ticket"]), ("implement", 11))
        self.assertEqual(result["retro_file"], self.path)
        self.assertEqual(self.run_task("research")["task"], "complete")
        self.ticket["body"] += " changed"
        self.assertNotEqual(self.run_task()["task"], "implement")

    def test_provenance(self):
        self.parent = "CLOSED"
        self.assertNotEqual(self.run_task()["task"], "implement")
        self.parent = "OPEN"
        self.report["user"]["login"] = "outsider"
        self.assertNotEqual(self.run_task()["task"], "implement")
        self.report["user"]["login"] = "Sanghvimanav"
        self.ticket["labels"].append(dict(name="ready-for-human"))
        self.assertNotEqual(self.run_task()["task"], "implement")

    def test_categories(self):
        for kind, path in [("docs", "docs/ai/checks.md"), ("tool", "scripts/dev/show_counts.py")]:
            self.report["body"] = self.marker+"\n"+self.line(kind, path)
            self.assertEqual(self.run_task()["task"], "implement")
        for kind, path in [("tool","scripts/factory.py"), ("docs","docs/ai/implementation-plan.md"),
                           ("test","ml/tests/../run.py"), ("docs","AGENTS.md"), ("research",self.path)]:
            with self.assertRaises(ValueError):
                self.line(kind, path)

    def prepare_pr(self):
        self.ticket["closedByPullRequestsReferences"] = [dict(number=12)]
        self.pr = dict(number=12, headRefOid="head", baseRefOid="base", state="OPEN",
            author=dict(login="Sanghvimanav"), isCrossRepository=False, headRefName="factory/11",
            baseRefName="main", closingIssuesReferences=[dict(url="ticket")], isDraft=False,
            mergeStateStatus="CLEAN", reviewDecision="", changedFiles=1, additions=10, deletions=0,
            files=[dict(path=self.path, changeType="ADDED")], statusCheckRollup=[
                dict(status="COMPLETED", conclusion="SUCCESS", name=n, workflowName=workflow)
                for n, workflow in [("Headless test suite", "Godot Tests"),
                                    ("Python value-model tests", "Value Model Tests")]])

    def test_retro_categories_enter_independent_review_for_merge(self):
        self.prepare_pr()
        for category, path, change in [("test", self.path, "ADDED"),
                                       ("docs", "docs/ai/checks.md", "MODIFIED"),
                                       ("tool", "scripts/dev/show_counts.py", "ADDED")]:
            with self.subTest(category=category):
                self.report["body"] = self.marker+"\n"+self.line(category, path)
                self.pr["files"] = [dict(path=path, changeType=change)]
                self.assertEqual(self.run_task()["task"], "independent-review-before-merge")

    def test_retro_merge_vetoes(self):
        self.prepare_pr()
        for changes in (dict(isDraft=True), dict(reviewDecision="CHANGES_REQUESTED"),
                        dict(mergeStateStatus="BLOCKED"), dict(additions=101), dict(changedFiles=2),
                        dict(baseRefOid="stale"), dict(isCrossRepository=True),
                        dict(files=[dict(path=self.path, changeType="MODIFIED")])):
            with self.subTest(changes=changes), patch.dict(self.pr, changes):
                self.assertNotEqual(self.run_task()["task"], "independent-review-before-merge")
        check = self.pr["statusCheckRollup"][0]
        for changes in (dict(status="IN_PROGRESS"), dict(conclusion="FAILURE"),
                        dict(conclusion="SKIPPED"), dict(workflowName="Unknown")):
            with patch.dict(check, changes):
                self.assertNotEqual(self.run_task()["task"], "independent-review-before-merge")
        self.config["retro_auto_merge"] = False
        self.assertEqual(self.run_task()["task"], "independent-review-for-owner")
        self.pr["files"][0]["path"] = "scripts/factory.py"
        self.assertEqual(self.run_task("rework")["task"], "hold")

    def test_closing_retro_and_kill_switch(self):
        self.marker = "<!-- hex-plan:10:initial -->"
        self.report["body"] = self.marker+"\n"+self.line()
        self.assertEqual(self.run_task()["task"], "implement")
        self.config["retro_auto_approval"] = False
        self.assertEqual(self.run_task()["task"], "complete")

    def test_label_alone_or_duplicate_perspective_does_not_admit(self):
        self.report["body"] = self.marker
        self.assertEqual(self.run_task()["task"], "complete")
        self.report["body"] += "\n"+self.line()+"\n"+self.line()
        self.assertEqual(self.run_task()["task"], "complete")

    def test_ambiguous_approval_report_holds_planning(self):
        self.report["body"] += "\n" + self.line()
        self.assertEqual(self.run_task("plan")["task"], "hold")

    def test_helper_round_trip_and_existing_test(self):
        import retro_approval
        report = dict(task="retro", marker=self.marker, tickets=[1], main="base", training_frozen=False)
        with patch.object(retro_approval, "snapshot", return_value=report), patch.object(
                retro_approval, "gh", return_value=self.ticket), patch.object(
                retro_approval.subprocess, "check_output", return_value="") as files:
            line = retro_approval.prepare("retro", 11, "development", "test", self.path)
            self.assertEqual(line, self.line())
            self.assertEqual(files.call_args.args[0][0], "/usr/bin/git")
            files.return_value = "100644 blob existing"
            with self.assertRaises(ValueError):
                retro_approval.prepare("retro", 11, "development", "test", self.path)
