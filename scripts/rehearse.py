"""Offline rehearsal. Run with Python 3.11 in the factory checkout. No network."""
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
import subprocess
from unittest.mock import patch
from types import SimpleNamespace
import tempfile
import unittest

import merge_gate
import factory_learning
import factory
import factory_research as research
from test_factory_research import TicketCycle


class Cycle(TicketCycle):
    def setUp(self):
        # TicketCycle stubs GitHub and controller writes. Only the merge gate
        # needs real git diff and an emulated gh merge in the disposable repo.
        self.runs = {}
        self.jobs = {}
        self.db = defaultdict(list)
        self.comment_ids = count(1)
        self.prs = {}
        self.repo_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.repo_dir.cleanup)
        self.repo = Path(self.repo_dir.name)
        self.run_process = subprocess.run
        super().setUp()
        self.enterContext(patch.object(merge_gate, "__file__", str(self.repo / "scripts/merge_gate.py")))
        self.db[8] = self.comments
        gate = patch.object(
            merge_gate, "subprocess", SimpleNamespace(check_output=self.git_output, run=self.squash, PIPE=subprocess.PIPE)
        )
        gate.start()
        self.addCleanup(gate.stop)
        self.issues = {8: self.issue}
        self.git("init", "-b", "main")
        self.git("commit", "--allow-empty", "-m", "fixture")
        self.main = self.git("rev-parse", "HEAD")
        self.git("init", "--bare", "host.git")
        self.git("remote", "add", "fixture", str(self.repo / "host.git"))
        self.git("push", "fixture", "main")
        self.git("clone", "--bare", ".", "alternate.git")
        lock = (
            Path(self.git("rev-parse", "--path-format=absolute", "--git-common-dir"))
            / "hex-factory.lock"
        )
        lock.mkdir()
        with self.assertRaises(FileExistsError):
            lock.mkdir()
        lock.rmdir()
        print("local lock excludes second claimant")

    def git(self, *args):
        # Only local operations in a new temporary repository with a file-only remote.
        with subprocess.Popen(
            [
                "/usr/bin/git",
                "-c",
                "protocol.allow=never",
                "-c",
                "protocol.file.allow=always",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=self.repo,
            text=True,
            env={"PATH": "/usr/bin:/bin", "HOME": str(self.repo), "GIT_CONFIG_NOSYSTEM": "1"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as p:
            out, err = p.communicate()
            if p.returncode:
                raise RuntimeError(err)
            return out.strip()

    def gh(self, *args):
        if args[:2] == ("api", "graphql"):
            n = int(args[-1].split("=")[1])
            if "reviewThreads" in args[3]:
                self.assertIn(n, self.prs)
                repository = dict(
                    pullRequest=dict(
                        reviewRequests=dict(totalCount=0), reviewThreads=dict(totalCount=0, nodes=[])
                    )
                )
            else:
                nodes = [
                    self.prs[link["number"]] for link in self.issues[n]["closedByPullRequestsReferences"]
                ]
                repository = dict(
                    issue=dict(closedByPullRequestsReferences=dict(nodes=nodes, totalCount=len(nodes)))
                )
            return dict(data=dict(repository=repository))
        if args[0] == "api":
            route = args[-1]
            if "commits/main" in args[1]:
                return self.main
            if "issues/comments?since=" in route:
                return [[c for n in self.prs for c in self.db[n]]]
            if "/pulls/" in route:
                return [[]]
            if "--paginate" in args:
                return [self.db[int(route.split("/")[-2])]]
            if "matching-refs" in route:
                return []
            if "compare/" in route:
                base, head = route.split("/")[-1].split("...")
                if base == head:
                    return dict(status="identical")
                return dict(status="ahead" if self.git("merge-base", base, head) == base else "diverged")
            if "actions/runs/" in route:
                return self.runs[int(route.split("/")[-1])]
            if "actions/jobs/" in route:
                return self.jobs[int(route.split("/")[-1])]
        if args[:2] == ("pr", "list"):
            return [
                dict(number=k)
                for k, v in self.prs.items()
                if v["headRefName"] == args[args.index("--head") + 1]
            ]
        if args[:2] == ("pr", "view"):
            return self.prs[int(args[2])]
        if args[:2] == ("issue", "view") and args[2] not in ("7", "8"):
            return self.issues[int(args[2])]
        return super().gh(*args)

    def post(self, n, body):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        comment_id = next(self.comment_ids)
        self.db[n].append(
            dict(
                body=body,
                id=comment_id,
                user=dict(login="Sanghvimanav"),
                created_at=now,
                updated_at=now,
                html_url=f"https://github.com/{factory.PROJECT}/pull/{n}#issuecomment-{comment_id}",
            )
        )

        return self.db[n][-1]["id"]

    def expect(self, task, mode="work"):
        result = factory.snapshot(mode)
        self.assertEqual(result["task"], task, result)
        print(mode, "→", task)
        return result

    def add_ticket(self, n):
        self.issues[n] = dict(
            self.issue,
            number=n,
            url=f"ticket-{n}",
            state="OPEN",
            stateReason=None,
            title="Cover an edge case",
            body=f"<!-- hex-proposal:7:test-{n} -->\nCover a boundary",
            author=dict(login="Sanghvimanav"),
            closedByPullRequestsReferences=[],
        )

    def exercise_pr(self, n, path):
        ticket = self.issues[n]
        self.expect("implement")
        self.git("checkout", "-b", f"factory/{n}")
        file = self.repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("assert 1 + 1 == 2\n")
        self.git("add", path)
        self.git("commit", "-m", "Initial synthetic change")
        self.git("push", "fixture", f"factory/{n}")
        number = 100 + n
        ticket["closedByPullRequestsReferences"] = [dict(number=number)]
        pr = self.prs[number] = dict(
            number=number,
            state="OPEN",
            author=ticket["author"],
            headRefName=f"factory/{n}",
            baseRefName="main",
            baseRefOid=self.main,
            headRefOid=self.git("rev-parse", "HEAD"),
            closingIssuesReferences=[dict(url=ticket["url"])],
            isCrossRepository=False,
            mergeStateStatus="CLEAN",
            reviewDecision="",
            statusCheckRollup=[],
            title=ticket["title"],
            body=f"Closes #{n}",
            isDraft=False,
            files=[dict(path=path, changeType="ADDED")],
            changedFiles=1,
            additions=1,
            deletions=0,
        )
        for i in (1, 2):
            head = pr["headRefOid"]
            if i == 1:
                self.ci(pr, "FAILURE")
                self.expect("check-ci")
            else:
                self.ci(pr)
                job = self.expect("independent-review-before-merge")
                review = self.post(
                    number,
                    f"<!-- hex-review:{number}:{self.main}:{head} -->\n<!-- hex-verdict:rework -->\n<!-- hex-findings:missing-test -->\n<!-- hex-axes:standards=pass,spec=fail -->",
                )
                self.expect("hold")
                with self.assertRaisesRegex(ValueError, "Review is missing, blocked or stale"):
                    merge_gate.merge(number, self.main, head, review, job["review_context"])
                self.assertEqual(self.git("rev-parse", "main"), self.main)
            job = self.expect("rework", "rework")
            self.assertEqual(job["attempt"], i)
            if i == 1:
                # A fourth attempt on a fresh revision must go to the owner.
                with patch.dict(self.db, {n: []}):
                    for attempt in range(1, 4):
                        self.post(n, f"<!-- hex-rework:{number}:{attempt}:{str(attempt)*40} -->")
                    self.expect("escalate", "rework")
            self.post(n, job["marker"])
            self.expect("claimed", "rework")
            file.write_text(file.read_text() + f"assert {i} > 0\n")
            self.git("commit", "-am", "Synthetic correction")
            self.assertEqual(
                self.git("ls-remote", "fixture", f"refs/heads/factory/{n}").split()[0], head
            )
            self.git("push", "fixture", f"factory/{n}")
            pr["headRefOid"] = self.git("rev-parse", "HEAD")
            pr["additions"] += 1
        self.ci(pr)
        self.expect("waiting", "rework")
        job = self.expect("independent-review-before-merge")
        head = job["head"]
        body = (
            f"<!-- hex-review:{number}:{self.main}:{head} -->\n<!-- hex-verdict:pass -->\n<!-- hex-findings:none -->\n<!-- hex-axes:standards=pass,spec=pass -->\n"
            f'<!-- hex-context:{job["review_context"]} -->\nStandards passed. Spec passed.'
        )
        with self.assertRaisesRegex(ValueError, "Unapproved path"):
            merge_gate.verify_diff(self.main, head, [dict(path="outside", changeType="ADDED")])
        # A caller's clone has no reviewed head and must never hold this pass.
        alternate = self.repo / "alternate.git"
        with patch.dict(os.environ, GIT_DIR=str(alternate)):
            merge_gate.publish_and_merge(number, self.main, head, job["review_context"], body)
        review = self.db[number][-1]["id"]
        self.assertFalse((alternate / "hex-merge-claims").exists())
        self.assertTrue((self.repo / ".git/hex-merge-claims" / str(review)).is_dir())
        self.assertEqual(self.git("rev-parse", "main^{tree}"), self.git("rev-parse", head + "^{tree}"))
        print("reviewed local squash", number)

    def ci(self, pr, conclusion="SUCCESS"):
        checks = pr["statusCheckRollup"] = []
        for workflow, name, file in [
            ("Godot Tests", "Headless test suite", "godot-tests.yml"),
            ("Value Model Tests", "Python value-model tests", "value-model-tests.yml"),
        ]:
            i = len(self.runs) + 1
            head = pr["headRefOid"]
            url = f"https://github.com/{factory.PROJECT}/actions/runs/{i}/job/{i}"
            checks.append(
                dict(
                    name=name,
                    workflowName=workflow,
                    status="COMPLETED",
                    conclusion=conclusion,
                    detailsUrl=url,
                )
            )
            self.runs[i] = dict(
                head_sha=head,
                run_attempt=1,
                event="pull_request",
                status="completed",
                conclusion=conclusion.lower(),
                path=".github/workflows/" + file,
                head_repository=dict(full_name=factory.PROJECT),
                pull_requests=[dict(number=pr["number"], head=dict(sha=head), base=dict(sha=self.main))],
            )
            self.jobs[i] = dict(run_id=i, run_attempt=1, name=name, conclusion=conclusion.lower())

    def git_output(self, command, **kwargs):
        self.assertEqual(command[0], "/usr/bin/git")
        return self.run_process(command, stdout=subprocess.PIPE, check=True, **kwargs).stdout

    def squash(self, command, **kwargs):
        if command[:2] == ["gh", "api"]:
            number = int(command[2].split("/")[-2])
            self.assertEqual(command[2], f"repos/{factory.PROJECT}/issues/{number}/comments")
            comment = self.post(number, json.loads(kwargs["input"])["body"])
            return SimpleNamespace(stdout=str(comment))
        number = int(command[3])
        pr = self.prs[number]
        ticket = self.issues[int(pr["headRefName"].split("/")[1])]
        head = self.git("ls-remote", "fixture", "refs/heads/" + pr["headRefName"]).split()[0]
        self.assertEqual(
            command,
            [
                "gh",
                "pr",
                "merge",
                str(number),
                "-R",
                factory.PROJECT,
                "--squash",
                "--match-head-commit",
                head,
            ],
        )
        self.git("checkout", "main")
        self.git("merge", "--squash", head)
        self.git("commit", "-m", "Local fixture squash")
        self.main = self.git("rev-parse", "HEAD")
        self.git("push", "fixture", "main")
        self.assertEqual(self.git("ls-remote", "fixture", "refs/heads/main").split()[0], self.main)
        ticket.update(state="CLOSED", stateReason="COMPLETED")
        pr.update(
            state="MERGED",
            merged=True,
            mergeCommit=dict(oid=self.main),
            repository=dict(nameWithOwner=factory.PROJECT),
        )

    def test_cycle(self):
        self.add_ticket(6)
        self.issues[6].update(state="CLOSED", stateReason="COMPLETED")
        predecessor = dict(
            kind="engineering",
            number=6,
            scope="Bootstrap",
            delivery_exception="Owner accepted the existing fixture.",
        )
        with patch.dict(self.config, tickets=[predecessor]):
            self.assertEqual(self.expect("plan", "plan")["tickets"], [6])
        # Simulate owner approval of the next roster on main.
        path = "ml/tests/test_example.py"
        self.config["tickets"].insert(
            0, dict(kind="engineering", number=9, scope="test", auto_merge_files=[path])
        )
        self.add_ticket(9)
        self.expect("waiting", "plan")
        self.exercise_pr(9, path)
        self.expect("await-experiment")
        draft = research.draft(self.proposal)
        preview = research.cycle("preview")
        self.assertEqual(draft["binding"], preview["binding"])
        print("research → draft → preview")
        result = research.cycle("run")
        self.assertEqual(result["task"], "review")
        review = dict(
            trial=result["trial"],
            replays={},
            regression_review="Passed",
            tradeoffs="SYNTHETIC",
            findings=[],
        )
        self.assertEqual(research.cycle("finish", review)["task"], "delivered")
        self.assertNotIn("SYNTHETIC", self.comments[0]["body"])
        print("research → synthetic arms → evaluation → verified delivery")
        self.expect("complete")
        self.assertEqual(
            sum(event["action"] == "finish" for event in self.controller.status()["events"]), 2
        )
        with patch.dict(self.issue, body="Edited after delivery"):
            self.expect("evidence-gap", "plan")
        retro = self.expect("retro", "retro")
        self.add_ticket(10)
        path = "ml/tests/test_retro_example.py"
        line = factory.approval_line(retro["marker"], self.issues[10], "development", "test", path)
        self.post(7, retro["marker"] + "\n" + line)
        self.expect("waiting", "retro")
        self.assertEqual(self.expect("waiting", "plan")["ticket"], 10)
        self.exercise_pr(10, path)
        self.expect("complete")
        plan = self.expect("plan", "plan")
        self.assertEqual(plan["recurring_findings"], {"missing-test": [109, 110]})
        self.post(7, plan["marker"] + "\nFixture proposal only")
        self.expect("waiting", "plan")
        self.post(7, "/factory-plan fixture reply")
        self.expect("plan", "plan")
        print("two distinct PRs → recurring finding → planner follow-up")
        self.add_ticket(11)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = factory_learning.run(root, stop_after=1)
            self.assertEqual(first["status"], "stopped")
            final = factory_learning.run(root)
            self.assertEqual(
                (final["status"], final["charged_units"], final["champion"]),
                ("human_test_hold", 4, "handwritten"),
            )
            self.assertEqual(first["lineage"][0]["checkpoint"], final["lineage"][1]["parent"])
            self.assertEqual(factory_learning.run(root), final)
            print("offline learning → stopped → resumed → human test hold")
        entry = dict(kind="experiment", number=11, scope="Phase 3 self-play and training")
        self.config["tickets"].append(entry)
        self.expect("await-experiment", "research")
        self.issues[11].update(state="CLOSED", stateReason="COMPLETED")
        self.expect("evidence-gap", "plan")
        record = dict.fromkeys(factory.FIELDS, "fixture")
        record.update(
            checkpoint=final["lineage"][-1]["checkpoint"],
            revision=self.main,
            outcome="fresh-improvement",
            playable=True,
        )
        entry["record"] = record
        self.expect("creator-test", "plan")
        entry["creator_result"] = dict(
            checkpoint=record["checkpoint"],
            revision=self.main,
            record_id="fixture",
            wins=16,
            losses=2,
            draws=1,
            unresolved=1,
            ticket=42,
            complete=True,
            fresh_both_factions=True,
            fair_observations=True,
            turn_ms=5000,
        )
        self.expect("freeze")
        self.assertTrue(self.expect("plan", "plan")["training_frozen"])

    def test_failure_paths(self):
        self.add_ticket(9)
        self.config["tickets"] = [dict(number=9, kind="engineering", scope="example")]
        self.issues[9].update(state="CLOSED", stateReason="COMPLETED")
        self.expect("hold", "plan")
        self.expect("hold")
        self.issues[9].update(state="CLOSED", stateReason="NOT_PLANNED")
        self.expect("hold")
        self.expect("waiting", "plan")
        self.issues[9].update(state="OPEN", stateReason=None)
        self.issues[9]["blockedBy"] = dict(nodes=[dict(state="OPEN")], totalCount=1)
        self.expect("blocked")
        self.config["tickets"] = [self.entry]
        self.issue["blockedBy"] = dict(nodes=[dict(state="OPEN")], totalCount=1)
        self.expect("hold", "research")
        self.issue["blockedBy"] = dict(nodes=[], totalCount=0)
        with patch.dict(self.issue, title="Edited request"):
            self.assertEqual(research.cycle("preview")["task"], "hold")
            self.assertEqual(research.cycle("run")["task"], "hold")
        self.controller.pause("fixture hold")
        self.assertEqual(research.cycle("preview")["task"], "preview")
        with self.assertRaises(ValueError):
            research.cycle("run")
        self.assertFalse(self.controller.status()["experiments"])
        print("controller pause blocked measurement after preview")
        self.config["tickets"] = []
        self.expect("hold", "plan")
        self.config["tickets"] = [dict(number=9, kind="experiment", scope="training")]
        self.expect("await-experiment", "research")
        for key in ("trial", "control"):
            entry = json.loads(json.dumps(self.entry))
            item = entry["comparison"][int(key == "trial")]
            item["record"]["frozen_conditions"]["challenger"]["kind"] = "neural"
            with self.assertRaises(ValueError):
                research.draft(dict(milestone_ticket=7, entry=entry))
        print("unsupported neural comparison rejected")


if __name__ == "__main__":
    print(
        "Offline only. Real Git, controller journal and synthetic learning. Simulated GitHub, CI, reviews, Arena and creator series."
    )
    unittest.main(defaultTest=["Cycle.test_cycle", "Cycle.test_failure_paths"], verbosity=2)
