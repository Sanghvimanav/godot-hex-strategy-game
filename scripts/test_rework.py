import unittest
from unittest.mock import patch

import factory


def comment(body, login="Sanghvimanav", number=1):
    return dict(body=body, user=dict(login=login), id=number,
                html_url=f"https://github.com/{factory.PROJECT}/pull/9#issuecomment-{number}")


BASE, HEAD = "a"*40, "b"*40
MARKER = f"<!-- hex-review:9:{BASE}:{HEAD} -->"
REVIEW = MARKER + "\n<!-- hex-verdict:rework -->\n<!-- hex-findings:missing-test,scope -->"


class Rework(unittest.TestCase):
    def setUp(self):
        self.job = dict(task="independent-review-for-owner", main=BASE, head=HEAD, pr=9, ticket=7)
        self.pr = dict(isDraft=False, reviewDecision="", mergeStateStatus="CLEAN", statusCheckRollup=[])

    def check(self, reviews, claims=()):
        with patch.object(factory, "gh", side_effect=[[reviews], [claims]]):
            return factory.rework(self.job.copy(), self.pr)

    def test_only_current_owner_failure(self):
        for rows in ([], [comment(REVIEW, "outsider")], [comment(REVIEW.replace(HEAD, BASE))],
                     [comment(REVIEW.replace("rework", "pass"))], [comment(REVIEW)]*2):
            self.assertNotEqual(self.check(rows)["task"], "rework")
        result = self.check([comment(REVIEW)])
        self.assertEqual((result["task"], result["attempt"]), ("rework", 1))
        self.assertEqual(self.check([comment(REVIEW)], [comment(result["marker"])])["task"], "claimed")

    def test_attempt_limit_survives_new_heads(self):
        claims = [comment(f'<!-- hex-rework:9:{i}:{str(i)*40} -->') for i in range(1,4)]
        self.assertEqual(self.check([comment(REVIEW)], claims[:2])["attempt"], 3)
        self.assertEqual(self.check([comment(REVIEW)], claims)["task"], "escalate")

    def test_ci_waits_for_completion(self):
        self.job["task"] = "check-ci"
        failed = dict(status="COMPLETED", conclusion="FAILURE", name="Headless test suite",
                      workflowName="Godot Tests")
        self.pr["statusCheckRollup"] = [failed, dict(status="IN_PROGRESS")]
        self.assertNotEqual(self.check([])["task"], "rework")
        self.pr["statusCheckRollup"].pop()
        self.assertEqual(self.check([])["task"], "rework")
        self.pr["isDraft"] = True
        self.assertNotEqual(self.check([])["task"], "rework")

    def test_repeat_occurrences_are_distinct_prs(self):
        same = comment(REVIEW.replace(HEAD, "c"*40))
        other = comment(REVIEW.replace("review:9:", "review:10:").replace(",scope", ""))
        other["html_url"] = other["html_url"].replace("pull/9", "pull/10")
        patterns = factory.finding_patterns([comment(REVIEW), same, other, comment(REVIEW, "outsider")])
        self.assertEqual(patterns, {"missing-test":[9, 10]})

    def test_eligible_pr_reaches_rework_only(self):
        ticket = dict(number=7, state="OPEN", url="ticket", labels=[dict(name="ready-for-agent")],
                      blockedBy=dict(nodes=[], totalCount=0), closedByPullRequestsReferences=[dict(number=9)])
        pr = dict(self.pr, number=9, headRefOid=HEAD, baseRefOid=BASE, state="OPEN",
                  author=dict(login="Sanghvimanav"), isCrossRepository=False, headRefName="factory/7",
                  baseRefName="main", closingIssuesReferences=[dict(url="ticket")], files=[], changedFiles=0,
                  statusCheckRollup=[dict(name=n, status="COMPLETED", conclusion="SUCCESS")
                                     for n in factory.REQUIRED])
        config = dict(active=True, tickets=[dict(kind="engineering", scope="test", number=7)])
        answers = [BASE, [dict(path="docs/agents/factory.json")], ticket, [dict(number=9)],
                   pr, dict(status="ahead"), [[comment(REVIEW)]], [[]]]
        with patch.object(factory, "gh", side_effect=answers), patch.object(
                factory.subprocess, "check_output", return_value=factory.json.dumps(config)):
            result = factory.snapshot("rework")
        self.assertEqual(result["task"], "rework")
        self.assertEqual(result["marker"], f"<!-- hex-rework:9:1:{HEAD} -->")

    def test_retro_filters_old_reviews_across_pages(self):
        old = dict(comment(REVIEW), created_at="2000-01-01T00:00:00Z")
        new = dict(comment(REVIEW.replace("review:9:", "review:10:")), created_at="2099-01-01T00:00:00Z")
        new["html_url"] = new["html_url"].replace("pull/9", "pull/10")
        with patch.object(factory, "gh", return_value=[[old], [new]]):
            self.assertEqual(factory.recent_patterns(), {})
            old["created_at"] = new["created_at"]
            self.assertEqual(factory.recent_patterns()["scope"], [9, 10])
