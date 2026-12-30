import unittest
from unittest.mock import patch

import factory


class Admission(unittest.TestCase):
    def setUp(self):
        self.t = dict(number=1, url="ticket", state="OPEN", assignees=[],
                      labels=[dict(name="ready-for-agent")],
                      blockedBy=dict(nodes=[], totalCount=0),
                      closedByPullRequestsReferences=[dict(number=2)])
        path = "docs/ai/checks.md"
        self.entry = dict(number=1, auto_merge_files=[path])
        self.pr = dict(number=2, state="OPEN", isCrossRepository=False,
                       author=dict(login="Sanghvimanav"), headRefName="factory/1",
                       baseRefName="main", baseRefOid="base", isDraft=False,
                       mergeStateStatus="CLEAN", reviewDecision="",
                       closingIssuesReferences=[dict(url="ticket")],
                       statusCheckRollup=[dict(name=n, status="COMPLETED", conclusion="SUCCESS")
                                          for n in factory.REQUIRED],
                       files=[dict(path=path, changeType="MODIFIED")],
                       changedFiles=1, additions=2, deletions=1)

    def result(self, **changes):
        return factory.decide(self.t, self.entry, {**self.pr, **changes}, "base")

    def test_missing_authorization(self):
        with patch.object(factory, "gh", side_effect=["base", []]):
            self.assertEqual(factory.snapshot()["task"], "paused")

    def test_duplicate(self):
        self.assertEqual(factory.decide(self.t, self.entry, None, "base"), "hold")
        self.t["closedByPullRequestsReferences"] = []
        self.assertEqual(factory.decide(self.t, self.entry, None, "base"), "implement")

    def test_blockers(self):
        self.t["blockedBy"]["totalCount"] = 1
        self.assertEqual(self.result(), "blocked")
        self.t["blockedBy"]["nodes"] = [dict(state="OPEN")]
        self.assertEqual(self.result(), "blocked")

    def test_review(self):
        self.assertEqual(self.result(), "independent-review-before-merge")
        self.assertEqual(self.result(baseRefOid="other"), "refresh")
        self.assertEqual(self.result(isCrossRepository=True), "hold")
        self.assertEqual(self.result(statusCheckRollup=[]), "check-ci")
        self.pr["statusCheckRollup"][0]["conclusion"] = "FAILURE"
        self.assertEqual(self.result(), "check-ci")

    def test_owner(self):
        for change in [dict(additions=100), dict(changedFiles=2), dict(isDraft=True),
                       dict(reviewDecision="CHANGES_REQUESTED"), dict(mergeStateStatus="BLOCKED")]:
            self.assertEqual(self.result(**change), "independent-review-for-owner")
        for path in ["AGENTS.md", "ml/tests/test_existing.py", "docs/agents/factory.json"]:
            self.entry["auto_merge_files"] = [path]
            self.pr["files"][0]["path"] = path
            self.assertEqual(self.result(), "independent-review-for-owner")

    def active(self, responses):
        self.entry.update(scope="Correct one command", kind="engineering")
        with patch.object(factory, "gh", side_effect=[
                "base", [dict(path="docs/agents/factory.json")], self.t, *responses]), \
                patch.object(factory.subprocess, "check_output", return_value=
                             factory.json.dumps(dict(active=True, tickets=[self.entry]))):
            return factory.snapshot()["task"]

    def test_branch_collision(self):
        self.t["closedByPullRequestsReferences"] = []
        self.assertEqual(self.active([[], [dict(ref="refs/heads/factory/10")]]), "implement")
        self.assertEqual(self.active([[], [dict(ref="refs/heads/factory/1")]]), "hold")

    def test_closed_engineering_needs_merged_delivery_on_main(self):
        self.t.update(state="CLOSED", stateReason="COMPLETED")
        linked = dict(data=dict(repository=dict(issue=dict(closedByPullRequestsReferences=
                      dict(totalCount=0, nodes=[])))))
        self.assertEqual(self.active([linked]), "hold")
        refs = linked["data"]["repository"]["issue"]["closedByPullRequestsReferences"]
        refs.update(totalCount=1, nodes=[dict(repository=dict(nameWithOwner=factory.PROJECT),
                    baseRefName="main", merged=True, mergeCommit=dict(oid="c"*40))])
        self.assertEqual(self.active([linked, dict(status="diverged")]), "hold")
        self.assertEqual(self.active([linked, dict(status="ahead")]), "complete")
        refs["nodes"][0]["merged"] = False
        self.assertEqual(self.active([linked]), "hold")
        self.entry["delivery_exception"] = "Owner verified manual documentation delivery"
        self.assertEqual(self.active([]), "complete")

    def test_stale_head(self):
        self.pr["headRefOid"] = "head"
        self.assertEqual(self.active([[dict(number=2)], self.pr, dict(status="diverged")]), "refresh")
        self.assertEqual(self.active([[dict(number=2)], self.pr, dict(status="ahead"), [],
            dict(data=dict(repository=dict(pullRequest=dict(reviewRequests=dict(totalCount=0),
                reviewThreads=dict(totalCount=0, nodes=[]))))), [], [], []]),
                         "independent-review-before-merge")


class Reports(unittest.TestCase):
    def run_report(self, task="plan", reason="COMPLETED", comments=(), parent=10):
        config = dict(milestone_ticket=parent, tickets=[dict(number=1, scope="example", kind="engineering", delivery_exception="owner verified")])
        responses = [dict(number=parent, state="OPEN")]
        if task == "plan":
            responses.append(dict(number=1, state="CLOSED", stateReason=reason))
        responses.append([[dict(user=dict(login="Sanghvimanav"), body=body, id=i)]
                          for i, body in enumerate(comments)])
        with patch.object(factory, "gh", side_effect=responses):
            return factory.report(task, config, "base", factory.date(2027, 1, 1))

    def test_requires_distinct_parent(self):
        for parent in (None, 1, True):
            self.assertEqual(self.run_report(parent=parent)["task"], "hold")

    def test_completion(self):
        self.assertEqual(self.run_report(reason="NOT_PLANNED")["task"], "waiting")
        self.assertEqual(self.run_report()["task"], "plan")

    def test_daily(self):
        marker = self.run_report("retro")["marker"]
        self.assertIn("2027-01-01", marker)
        self.assertEqual(self.run_report("retro", comments=[marker])["task"], "waiting")

    def test_rounds(self):
        first = self.run_report()["marker"]
        self.assertEqual(self.run_report(comments=[first, "ordinary comment"])["task"], "waiting")
        thread = [first, "/factory-plan answer"]
        second = self.run_report(comments=thread)["marker"]
        self.assertNotEqual(first, second)
        thread.extend([second, "/factory-plan revised"])
        third = self.run_report(comments=thread)["marker"]
        self.assertEqual(self.run_report(comments=thread+[third, "/factory-plan more"])["task"], "hold")


class Checkpoints(unittest.TestCase):
    def setUp(self):
        self.record = dict.fromkeys(factory.FIELDS, "verified")
        self.record.update(revision="f"*40, outcome="fresh-improvement", playable=True)
        self.entry = dict(number=1, scope="test", kind="experiment", record=self.record)
        self.series = dict(record_id="verified", revision="f"*40, checkpoint="verified",
                           wins=16, losses=1, draws=2, unresolved=1, ticket=34,
                           complete=True, fresh_both_factions=True, fair_observations=True,
                           turn_ms=5000)

    def test_evidence(self):
        for key in factory.FIELDS:
            with self.subTest(key=key):
                entry = dict(self.entry, record={**self.record, key:" "})
                self.assertEqual(factory.checkpoint_gate(entry), "evidence-gap")

    def test_trigger(self):
        self.assertEqual(factory.checkpoint_gate(self.entry), "creator-test")
        self.record["outcome"] = "diagnostic"
        self.assertIsNone(factory.checkpoint_gate(self.entry))
        self.entry["request_creator_test"] = True
        self.assertEqual(factory.checkpoint_gate(self.entry), "creator-test")

    def test_complete_series(self):
        self.entry["creator_result"] = self.series
        self.assertEqual(factory.checkpoint_gate(self.entry), "freeze")
        self.series.update(wins=15, unresolved=2)
        self.assertIsNone(factory.checkpoint_gate(self.entry))
        for change in [dict(checkpoint="older"), dict(wins=14), dict(turn_ms=5001),
                       dict(complete=False), dict(fair_observations=False), dict(losses=-1)]:
            self.entry["creator_result"] = dict(self.series, **change)
            self.assertEqual(factory.checkpoint_gate(self.entry), "creator-test")

    def test_request_once(self):
        config = dict(milestone_ticket=9, tickets=[self.entry, dict(number=2, scope="later")])
        responses = [dict(number=9, state="OPEN"), dict(number=1, state="CLOSED", stateReason="COMPLETED")]
        with patch.object(factory, "gh", side_effect=responses+[[]]):
            result = factory.report("plan", config, "base", factory.date.today())
        self.assertEqual(result["task"], "creator-test")
        comment = dict(user=dict(login="Sanghvimanav"), body=result["marker"])
        with patch.object(factory, "gh", side_effect=responses+[[[comment]]]):
            self.assertEqual(factory.report("plan", config, "base", factory.date.today())["task"], "waiting")

    def test_work_stops_before_next_ticket(self):
        config = dict(active=True, milestone_ticket=9, tickets=[self.entry, dict(number=2, scope="later")])
        for state, expected in [("OPEN", "await-experiment"), ("CLOSED", "creator-test")]:
            with patch.object(factory, "gh", side_effect=[
                    "base", [dict(path="docs/agents/factory.json")],
                    dict(state=state, stateReason="COMPLETED")]), \
                    patch.object(factory.subprocess, "check_output", return_value=factory.json.dumps(config)):
                self.assertEqual(factory.snapshot()["task"], expected)
