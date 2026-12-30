"""Synthetic GitHub boundary, no network or live merge."""
import json
import tempfile
import unittest
from unittest.mock import patch

import factory


BASE, HEAD = "a"*40, "b"*40
OWNER = "Sanghvimanav"
PASS = (f"<!-- hex-review:2:{BASE}:{HEAD} -->\n<!-- hex-verdict:pass -->\n"
        "<!-- hex-findings:none -->\n<!-- hex-axes:standards=pass,spec=pass -->\n"
        "<!-- hex-context:{context} -->\nStandards passed. Spec passed.")


class MergeGate(unittest.TestCase):
    def setUp(self):
        path = "docs/ai/checks.md"
        self.entry = dict(kind="engineering", number=1, scope="correct prose", auto_merge_files=[path])
        self.ticket = dict(number=1, url="ticket", title="Fix typo", body="only prose",
                           state="OPEN", labels=[dict(name="ready-for-agent")], assignees=[],
                           blockedBy=dict(nodes=[], totalCount=0),
                           closedByPullRequestsReferences=[dict(number=2)])
        self.pr = dict(number=2, state="OPEN", headRefOid=HEAD, baseRefOid=BASE,
                       author=dict(login=OWNER), headRefName="factory/1", isCrossRepository=False,
                       baseRefName="main", reviewDecision="", isDraft=False, mergeStateStatus="CLEAN",
                       closingIssuesReferences=[dict(url="ticket")], changedFiles=1, additions=1,
                       deletions=1, files=[dict(path=path, changeType="MODIFIED")], statusCheckRollup=[])
        self.comments, self.reviews, self.threads = [], [], []
        self.runs = {}
        for i, (workflow, name, file) in enumerate([
                ("Godot Tests", "Headless test suite", "godot-tests.yml"),
                ("Value Model Tests", "Python value-model tests", "value-model-tests.yml")], 1):
            url = f"https://github.com/{factory.PROJECT}/actions/runs/{i}/job/{i}"
            self.pr["statusCheckRollup"].append(dict(name=name, workflowName=workflow,
                status="COMPLETED", conclusion="SUCCESS", detailsUrl=url))
            self.runs[str(i)] = dict(head_sha=HEAD, run_attempt=1, event="pull_request", status="completed",
                conclusion="success", path=".github/workflows/"+file,
                head_repository=dict(full_name=factory.PROJECT),
                pull_requests=[dict(number=2, head=dict(sha=HEAD), base=dict(sha=BASE))])
        self.comment = dict(user=dict(login=OWNER), id=99, created_at="now", updated_at="now",
                            body=PASS.format(context=self.admit()["review_context"]))

    def gh(self, *args):
        if args[:2] == ("pr", "view"):
            return self.pr
        if args[:2] == ("pr", "list"):
            return [dict(number=2)]
        if args[:2] == ("issue", "view"):
            return self.ticket
        if args[1] == "graphql":
            return dict(data=dict(repository=dict(pullRequest=dict(
                reviewThreads=dict(totalCount=len(self.threads), nodes=self.threads),
                reviewRequests=dict(totalCount=0)))))
        if "--paginate" in args:
            endpoint = args[-1].split("?")[0]
            if endpoint.endswith("/issues/2/comments"):
                return [[], self.comments]
            if endpoint.endswith("/reviews"):
                return [self.reviews]
            return [[]]
        if "commits/main" in args[1]:
            return BASE
        if "compare/" in args[1]:
            return dict(status="ahead")
        if "actions/jobs/" in args[1]:
            i = int(args[1].split("/")[-1])
            return dict(run_id=i, run_attempt=1, conclusion="success",
                        name=self.pr["statusCheckRollup"][i-1]["name"])
        if "actions/runs/" in args[1]:
            return self.runs[args[1].split("/")[-1]]
        if "contents/docs" in args[1]:
            return [dict(path="docs/agents/factory.json")]
        self.fail(args)

    def admit(self, **kwargs):
        config = dict(active=True, tickets=[self.entry])
        with patch.object(factory, "gh", side_effect=self.gh), patch.object(
                factory.subprocess, "check_output", return_value=json.dumps(config)):
            return factory.snapshot(**kwargs)

    def test_pass_is_bound_to_reviewed_inputs(self):
        before = self.admit()
        self.assertIn("review_context", before)
        self.comments.append(self.comment)
        self.assertEqual(self.admit()["task"], "hold")
        result = self.admit(review_id=99)
        self.assertEqual(result["task"], "merge")
        self.assertEqual(result["review_context"], before["review_context"])
        self.ticket["body"] += " changed"
        self.assertEqual(self.admit(review_id=99)["task"], "hold")

    def test_blocked_or_ambiguous_reviews(self):
        self.comments.append(self.comment)
        posted = self.comment["body"]
        for body in [posted.replace("spec=pass", "spec=fail"), posted.replace(HEAD, BASE),
                     posted.replace("verdict:pass", "verdict:owner"), posted.replace("none", "scope"),
                     posted + "\n<!-- hex-verdict:rework -->"]:
            with self.subTest(body=body), patch.dict(self.comment, body=body):
                self.assertEqual(self.admit(review_id=99)["task"], "hold")
        self.assertEqual(self.admit(review_id=100)["task"], "hold")
        self.comments.append(dict(self.comment, id=100))
        self.assertEqual(self.admit(review_id=99)["task"], "hold")
        self.comments.pop()
        self.reviews.append(dict(state="CHANGES_REQUESTED"))
        self.assertEqual(self.admit(review_id=99)["task"], "hold")
        self.reviews.clear()
        self.threads.append(dict(isResolved=False))
        self.assertEqual(self.admit(review_id=99)["task"], "hold")

    def test_only_pull_request_checks_on_this_pair(self):
        self.comments.append(self.comment)
        for change in (dict(event="push"), dict(path=".github/workflows/other.yml"),
                       dict(head_sha=BASE), dict(pull_requests=[]), dict(conclusion="failure")):
            with self.subTest(change=change), patch.dict(self.runs["1"], change):
                self.assertEqual(self.admit(review_id=99)["task"], "hold")
        with patch.dict(self.pr["statusCheckRollup"][0], detailsUrl="https://example.com"):
            self.assertEqual(self.admit(review_id=99)["task"], "hold")

    def test_invalid_comment_id_never_reaches_git_or_github(self):
        import merge_gate

        with patch.object(factory.subprocess, "check_output") as command:
            for value in (0, -1, True, "99", "../99"):
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, "comment ID"):
                    merge_gate.merge(2, BASE, HEAD, value, "0"*64)
            command.assert_not_called()

    def test_bound_squash_rechecks_inputs_and_modes(self):
        import merge_gate

        common = self.enterContext(tempfile.TemporaryDirectory())
        context = self.admit()["review_context"]
        with patch.object(self, "comments", [dict(id=200, body="owner objection")]):
            replay = self.admit()["review_context"]
        self.comments.append(self.comment)
        config = dict(active=True, tickets=[self.entry])
        mode = "100644"
        target = "main"

        def read(command, **kwargs):
            if command[0] == "/usr/bin/git":
                if command[1] == "rev-parse":
                    return common
                return f":100644 {mode} abc def M\tdocs/ai/checks.md\n1\t1\tdocs/ai/checks.md\n"
            return json.dumps(config)

        def remote(*args):
            if args[1] == "user":
                return dict(login=OWNER)
            if args[-1] == "state,baseRefName,baseRefOid,headRefOid,mergeStateStatus":
                return dict(self.pr, baseRefName=target)
            if args[-1] == "state":
                return dict(state="MERGED" if args[0] == "pr" else "CLOSED")
            return self.gh(*args)

        with patch.object(factory, "gh", side_effect=remote), patch.object(
                factory.subprocess, "check_output", side_effect=read), patch.object(
                factory.subprocess, "run") as run:
            def attempt(pr=2, base=BASE, head=HEAD, token=context):
                self.comment["id"] += 1
                merge_gate.merge(pr, base, head, self.comment["id"], token)

            for invalid in (dict(pr=3), dict(base=HEAD), dict(head=BASE), dict(token="0"*64)):
                with self.assertRaisesRegex(ValueError, "stale"):
                    attempt(**invalid)
            self.comments.append(dict(id=200, body="owner objection"))
            with self.assertRaisesRegex(ValueError, "stale"):
                attempt(token=replay)
            with self.assertRaisesRegex(ValueError, "stale"):
                attempt()
            self.comments.pop()
            with self.assertRaisesRegex(ValueError, "already used"):
                merge_gate.merge(2, BASE, HEAD, self.comment["id"], context)
            mode = "120000"
            with self.assertRaisesRegex(ValueError, "Unapproved path"):
                attempt()
            mode = "100644"
            target = "other"
            with self.assertRaisesRegex(ValueError, "PR changed"):
                attempt()
            run.assert_not_called()
            target = "main"
            attempt()
            self.assertEqual(run.call_args.args[0], ["gh", "pr", "merge", "2", "-R", factory.PROJECT,
                                                   "--squash", "--match-head-commit", HEAD])
            with self.assertRaisesRegex(ValueError, "already used"):
                merge_gate.merge(2, BASE, HEAD, self.comment["id"], context)
            run.assert_called_once()

    def test_objection_during_last_read_backoff_stops_merge_without_reposting(self):
        import merge_gate
        import subprocess

        config = dict(active=True, tickets=[self.entry])
        context = self.admit()["review_context"]
        writes = []

        def send(cmd, **kwargs):
            writes.append(cmd)
            self.assertEqual(cmd[:2], ["gh", "api"])
            self.comments.append(self.comment)
            return subprocess.CompletedProcess(cmd, 0, stdout="99")

        def read(cmd, **kwargs):
            if cmd[1:3] == ["api", "user"]:
                return json.dumps(dict(login=OWNER))
            if "Accept: application/vnd.github.raw+json" in cmd:
                return json.dumps(config)
            if cmd[-1] == "state,baseRefName,baseRefOid,headRefOid,mergeStateStatus":
                if not self.reviews:
                    raise subprocess.TimeoutExpired(cmd, 45)
                return json.dumps(self.pr)
            return json.dumps(self.gh(*cmd[1:]))

        with patch.object(subprocess, "check_output", side_effect=read), patch.object(
                subprocess, "run", side_effect=send), patch.object(
                merge_gate, "claim_review") as claim, patch.object(merge_gate, "verify_diff"), patch(
                "time.sleep", side_effect=lambda _: self.reviews.append(dict(state="CHANGES_REQUESTED"))):
            with self.assertRaisesRegex(ValueError, "stale"):
                merge_gate.publish_and_merge(2, BASE, HEAD, context, self.comment["body"])
            claim.assert_called_once_with(99)
            self.assertEqual(len(writes), 1)
