"""Mac event routing with synthetic signals and no live Codex or GitHub calls."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import factory
import factory_dispatch as dispatch


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.job = dict(ticket=300, main="a" * 40, task="implement")
        self.launch = Mock()
        self.preflight = self.enterContext(patch.object(dispatch, "preflight"))
        self.signal = self.enterContext(
            patch.object(dispatch, "signal", return_value=1)
        )
        self.lookup = self.enterContext(
            patch.object(factory, "snapshot", return_value=self.job)
        )

    def tick(self, now=1):
        return dispatch.tick(self.root, self.launch, now)

    def test_first_signal_outage_uses_fresh_admission_and_fallback(self):
        self.signal.side_effect = dispatch.ReadFailure("test", True, "timeout", 1)
        self.tick()
        self.tick(30)
        self.tick(905)
        self.assertEqual(self.lookup.call_count, 2)
        self.launch.assert_called_once()

    def test_nested_dispatch_does_not_steal_lock(self):
        self.launch.side_effect = lambda *args: self.assertEqual(self.tick(), "busy")
        self.tick()
        self.launch.assert_called_once()

    def test_coalesce_restart_and_reconcile(self):
        self.tick()
        self.tick(30)
        self.lookup.assert_called_once()
        self.signal.return_value = 2
        self.tick(60)
        self.tick(1000)
        self.assertEqual(self.lookup.call_count, 3)
        self.launch.assert_called_once()
        self.job["ticket"] += 1
        self.tick(2000)
        self.assertEqual(self.launch.call_count, 2)

    def test_busy_does_not_consume_signal(self):
        lock = self.root / "hex-factory.lock"
        lock.mkdir()
        self.tick()
        self.launch.assert_not_called()
        lock.rmdir()
        self.tick()
        self.launch.assert_called_once()

    def test_preliminary_cannot_authorize_final_or_new_head(self):
        self.job.update(task="preview-review", pr=302, head="b" * 40)
        self.tick()
        self.signal.return_value = 2
        self.job.update(task="independent-review-before-merge")
        self.tick()
        self.signal.return_value = 3
        self.job.update(head="c" * 40)
        self.tick()
        self.assertEqual(
            [call.args[0] for call in self.launch.call_args_list],
            ["preview", "review", "review"],
        )
        self.assertNotEqual(
            self.launch.call_args_list[1].args[2], self.launch.call_args_list[2].args[2]
        )

    def test_rework_and_no_other_authority(self):
        for i, task in enumerate(
            (
                "paused",
                "hold",
                "complete",
                "research",
                "creator-test",
                "blocked",
                "waiting",
                "refresh",
                "await-experiment",
            )
        ):
            self.signal.return_value = i
            self.job.update(task=task)
            self.tick()
        self.launch.assert_not_called()
        self.job.update(task="rework", head="b" * 40, pr=302)
        self.tick(1001)
        self.assertEqual(self.launch.call_args.args[0], "rework")

    def test_contention_during_admission_preserves_pending_work(self):
        lock = self.root / "hex-factory.lock"
        self.lookup.side_effect = lambda **kw: (lock.mkdir(), self.job)[1]
        self.assertEqual(self.tick(), "busy")
        self.launch.assert_not_called()
        lock.rmdir()
        self.lookup.side_effect = None
        self.launch.side_effect = lambda *args: self.assertTrue(lock.exists())
        self.tick(30)
        self.launch.assert_called_once()
        self.assertFalse(lock.exists())

    def test_interrupted_or_exhausted_work_only_escalates(self):
        self.job.update(task="claimed", head="b" * 40, pr=302)
        self.tick()
        self.signal.return_value = 2
        self.job.update(task="escalate")
        self.tick()
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.args[0], "owner")

    def test_preflight_failure_retains_signal_without_claim(self):
        self.preflight.side_effect = [RuntimeError("offline"), "verified"]
        with self.assertRaisesRegex(RuntimeError, "offline"):
            self.tick()
        self.assertFalse((self.root / "hex-factory.lock").exists())
        self.launch.assert_not_called()
        self.tick(31)
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.args[-1], "verified")

    def test_uncertain_run_is_not_repeated(self):
        self.launch.side_effect = RuntimeError("interrupted")
        with self.assertRaises(RuntimeError):
            self.tick()
        self.tick(1000)
        self.launch.assert_called_once()


class Routing(unittest.TestCase):
    def setUp(self):
        import test_merge_gate

        self.fixture = test_merge_gate.MergeGate()
        self.fixture.setUp()
        self.config = dict(
            active=True, tickets=[self.fixture.entry], event_dispatch=True
        )

    def current(self):
        with patch.object(factory, "gh", side_effect=self.fixture.gh), patch.object(
            factory, "read_json", return_value=self.config
        ):
            return factory.snapshot(dispatch=True)["task"]

    def test_missing_or_false_opt_in(self):
        for value in (False, "true", None):
            self.config["event_dispatch"] = value
            self.assertEqual(self.current(), "paused")
        del self.config["event_dispatch"]
        self.assertEqual(self.current(), "paused")

    def test_wait_for_mergeability(self):
        self.fixture.pr["mergeStateStatus"] = "UNKNOWN"
        self.assertEqual(self.current(), "waiting")
        self.fixture.pr["mergeStateStatus"] = "CLEAN"
        self.assertEqual(self.current(), "independent-review-before-merge")

    def test_live_transition_through_real_admission(self):
        check = self.fixture.pr["statusCheckRollup"][0]
        check.update(status="IN_PROGRESS", conclusion=None)
        self.assertEqual(self.current(), "preview-review")
        self.fixture.pr["isDraft"] = True
        self.assertEqual(self.current(), "check-ci")
        self.fixture.pr["isDraft"] = False
        check.update(status="COMPLETED", conclusion="FAILURE")
        self.assertEqual(self.current(), "rework")
        check.update(conclusion="SUCCESS")
        self.assertEqual(self.current(), "independent-review-before-merge")
        self.fixture.comments.append(self.fixture.comment)
        self.assertEqual(self.current(), "hold")

    def test_workflow_uses_default_branch_and_no_checkout(self):
        source = (dispatch.ROOT / ".github/workflows/factory-events.yml").read_text()
        self.assertIn("permissions: {}", source)
        self.assertNotIn("uses:", source)
        self.assertNotIn("${{", source)
        for name in ("Godot Tests", "Value Model Tests"):
            self.assertIn(name, source)
        with patch.object(
            factory,
            "gh",
            return_value=dict(
                workflow_runs=[
                    dict(id=302, path="unrelated"),
                    dict(id=301, path=".github/workflows/factory-events.yml"),
                ]
            ),
        ) as gh:
            self.assertEqual(dispatch.signal(), 301)
            self.assertIn("status=success&branch=main", gh.call_args.args[1])

    def test_only_chatgpt_auth_and_no_paid_fallback(self):
        import subprocess

        with patch.object(
            dispatch.shutil, "which", return_value="/bin/codex"
        ), patch.object(
            subprocess,
            "run",
            return_value=subprocess.CompletedProcess([], 0, "API key", ""),
        ) as cli:
            with self.assertRaisesRegex(RuntimeError, "ChatGPT"):
                dispatch.preflight("build", {})
            cli.assert_called_once()

    def test_agent_uses_module_and_fixed_directory(self):
        with patch.object(
            dispatch.shutil, "which", side_effect=["/bin/gh", "/bin/codex"]
        ):
            settings = dispatch.agent()
        self.assertEqual(settings["WorkingDirectory"], str(dispatch.ROOT))
        self.assertEqual(settings["ProgramArguments"][-1], "--run")
        self.assertEqual(settings["StartInterval"], 30)


class WorkerInputs(unittest.TestCase):
    def test_pinned_revisions_fetched_before_each_role(self):
        import subprocess

        public = dict(private=False, full_name=factory.PROJECT)
        base, head = "a" * 40, "b" * 40
        for role in ("build", "preview", "review", "rework", "owner"):
            job = {"main": base} if role == "build" else {"main": base, "head": head}
            with self.subTest(role=role), patch.object(
                dispatch.shutil, "which", return_value="/bin/codex"
            ), patch.object(factory, "gh", return_value=public), patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    [], 0, "Logged in using ChatGPT", ""
                ),
            ) as run:
                dispatch.preflight(role, job)
                self.assertEqual(
                    run.call_args_list[1].args[0],
                    ["/usr/bin/git", "fetch", "--no-tags", "origin", *job.values()],
                )
                self.assertEqual(
                    [c.args[0][-1] for c in run.call_args_list[2:]],
                    [sha + "^{commit}" for sha in job.values()],
                )

    def test_status_supplies_complete_ticket_and_publication_context(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import sys

        import test_merge_gate

        f = test_merge_gate.MergeGate()
        f.setUp()
        f.pr["body"] = "Closes #1"
        cfg = dict(active=True, tickets=[f.entry], event_dispatch=True)

        def gh(*args):
            if args == ("api", "repos/" + factory.PROJECT):
                return dict(visibility="public")
            return f.gh(*args)

        with patch.object(sys, "argv", ["dispatcher", "--status"]), patch.object(
            factory, "gh", side_effect=gh
        ) as reads, patch.object(
            factory, "read_json", return_value=cfg
        ), redirect_stdout(
            StringIO()
        ) as out:
            dispatch.main()
        result = json.loads(out.getvalue())
        self.assertEqual(result["ticket_details"]["body"], f.ticket["body"])
        self.assertEqual(result["pr_details"]["headRefOid"], result["head"])
        for kind in ("issue", "pr"):
            self.assertEqual(
                sum(c.args[:2] == (kind, "view") for c in reads.call_args_list), 1
            )
