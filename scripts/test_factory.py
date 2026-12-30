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
        self.entry["scope"] = "Correct one command"
        with patch.object(factory, "gh", side_effect=[
                "base", [dict(path="docs/agents/factory.json")], self.t, *responses]), \
                patch.object(factory.subprocess, "check_output", return_value=
                             factory.json.dumps(dict(active=True, tickets=[self.entry]))):
            return factory.snapshot()["task"]

    def test_branch_collision(self):
        self.t["closedByPullRequestsReferences"] = []
        self.assertEqual(self.active([[], [dict(ref="refs/heads/factory/10")]]), "implement")
        self.assertEqual(self.active([[], [dict(ref="refs/heads/factory/1")]]), "hold")

    def test_stale_head(self):
        self.pr["headRefOid"] = "head"
        self.assertEqual(self.active([[dict(number=2)], self.pr, dict(status="diverged")]), "refresh")
        self.assertEqual(self.active([[dict(number=2)], self.pr, dict(status="ahead")]),
                         "independent-review-before-merge")
