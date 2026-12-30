"""Fault injection at the GitHub CLI boundary. No network."""
import io
import subprocess
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch, call

import factory


def failure(message):
    return subprocess.CalledProcessError(1, ["gh"], stderr=message)


class GitHubReads(unittest.TestCase):
    def setUp(self):
        self.out = self.enterContext(patch.object(subprocess, "check_output"))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.log = self.enterContext(redirect_stderr(io.StringIO()))

    def test_retry_then_recover(self):
        self.out.side_effect = [failure("gh: Bad Gateway (HTTP 502)"),
                                subprocess.TimeoutExpired(["gh"], 45), '{"number":300}']
        self.assertEqual(factory.gh("issue", "view", "300", "--json", "number"), {"number":300})
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2)])
        for part in ("issue view 300", "HTTP 502", "timeout", "attempt 2/3"):
            self.assertIn(part, self.log.getvalue())

    def test_transient_limit(self):
        for error in ("HTTP 429", "HTTP 503", "error connecting to api.github.com",
                      "dial tcp: lookup api.github.com: no such host", "connection reset by peer"):
            with self.subTest(error=error):
                self.out.reset_mock()
                self.out.side_effect = failure(error)
                with self.assertRaises(RuntimeError):
                    factory.gh("api", "user")
                self.assertEqual(self.out.call_count, 3)

    def test_permanent_http_and_unknown_errors_stop_and_redact(self):
        for error in ("HTTP 401", "HTTP 403", "HTTP 404", "unrecognized error"):
            self.out.reset_mock()
            self.out.side_effect = failure(error+" PRIVATE")
            with self.assertRaises(RuntimeError):
                factory.gh("api", "user")
            self.out.assert_called_once()
        self.sleep.assert_not_called()
        self.assertIn("HTTP 404", self.log.getvalue())
        self.assertNotIn("PRIVATE", self.log.getvalue())

    def test_writes_cannot_enter_retry_path(self):
        for cmd in (("pr","merge","302"), ("issue","close","300"), ("api","user","-XPOST"),
                    ("api","graphql","-f","query=mutation {x}"), ("api","user","-f","body=x")):
            with self.assertRaises(ValueError):
                factory.gh(*cmd)
        self.out.assert_not_called()

    def test_roster_read_and_malformed_json(self):
        self.out.side_effect = ['"base"', '[{"path":"docs/agents/factory.json"}]',
                                failure("HTTP 504"), '"base"', '[{"path":"docs/agents/factory.json"}]',
                                '{"active":false}']
        self.assertEqual(factory.snapshot()["task"], "paused")
        self.sleep.assert_called_once_with(1)
        self.out.side_effect = ["PRIVATE"]
        with self.assertRaises(RuntimeError):
            factory.gh("api", "user")
        self.assertNotIn("PRIVATE", self.log.getvalue())
