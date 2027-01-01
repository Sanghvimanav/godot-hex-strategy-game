"""Invented protocol and observations only, in isolated controller roots."""
from dataclasses import replace
import hashlib
import os
import subprocess
import multiprocessing
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from research_resources import Admission, Conditions, Request
import research_synthetic as synthetic


def invented(phase, protocol):
    return protocol == b"invented protocol"


def stalled(phase, protocol):
    if phase == "zerg-fog:off":
        time.sleep(30)
    return True


def orphan_control(phase, protocol):
    if phase == "zerg-fog:off":
        root = Path(os.environ["CONTROL_347"])
        child = subprocess.Popen([sys.executable, "-c",
                                  "import time, pathlib, sys; time.sleep(2); pathlib.Path(sys.argv[1]).touch()",
                                  str(root / "escaped")])
        (root / "started").touch()
        child.wait()
    return True


def invalid(phase, protocol):
    return False


class SyntheticTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.now = datetime(2026, 12, 25, 22, tzinfo=timezone.utc)
        self.conditions = Conditions(True, False, True, True)
        self.book = synthetic.SyntheticDecisions(
            self.root, clock=lambda: self.now, probe=lambda: self.conditions)
        self.book.controller.start("synthetic control")
        self.other = Admission(self.root, clock=self.book.clock, probe=self.book.probe)
        self.name = "exp-p3-266-common-reply-1"
        self.request = Request("other", "other:1", 5, 1, 0)
        self.fixture = self.root / "invented"
        self.fixture.write_bytes(b"fixture")
        self.enterContext(patch.object(synthetic, "FIXTURES", {
            self.fixture: hashlib.sha256(b"fixture").hexdigest()}))
        self.protocol = b"invented protocol"
        self.review = synthetic.Review(
            revision="a" * 40, protocol_sha256=hashlib.sha256(self.protocol).hexdigest(),
            runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            entry="invented", standards=True, spec=True, scientific=True)
        self.kw = dict(protocol=self.protocol, revision="a" * 40, seconds=30, worker_source=Path(__file__).resolve())

    def session(self, **changes):
        return self.book.session(self.review, **(self.kw | changes))

    def test_reject_invalid_or_ordinary(self):
        for bad in (dict(seconds=1801), dict(seconds=True),
                    dict(revision="b" * 40), dict(worker_source=Path("relative"))):
            with self.assertRaises(ValueError):
                self.session(**bad)
        for field in ("standards", "spec", "scientific"):
            with self.assertRaises(ValueError):
                self.book.session(replace(self.review, **{field: 1}), **self.kw)
        for param in ("games", "fits", "validation_seconds", "experiment", "incremental_usd"):
            with self.assertRaises(TypeError):
                self.session(**{param: 1})
        self.assertEqual(self.other.check(Request(self.name, "control", 30, 0, 0)), "invalid_budget")
        self.assertEqual(self.other.report()["seconds"]["used"], 0)
        self.assertEqual(self.other.report()["seconds"]["reserved"], 0)

    def test_settlement_replay_and_no_reuse(self):
        self.session()
        report = self.other.report()
        self.assertEqual(report["games"]["used"], 0)
        self.assertEqual(report["incremental_usd"]["used"], 0)
        self.assertEqual(report["seconds"]["reserved"], 0)
        self.assertGreaterEqual(report["seconds"]["used"], 1)
        self.assertFalse(self.book.controller.read_snapshot()["events"][-1]["failed"])
        with self.assertRaises(ValueError):
            self.session()
        with self.assertRaises(ValueError):
            self.other.finish(self.name + ":1", seconds=2, games=0)

    def test_battery(self):
        self.conditions = Conditions(True, True, False, True)
        with self.assertRaisesRegex(ValueError, "battery"):
            self.session()
        self.assertEqual(self.other.report()["seconds"]["reserved"], 0)

    def test_busy_before_entry(self):
        self.other.reserve(self.request)
        with self.assertRaisesRegex(ValueError, "busy"):
            self.session()

    def during_validation(self, action):
        samples = 0

        def probe():
            nonlocal samples
            samples += 1
            if samples == 3:
                action()
            return self.conditions

        self.book.probe = probe

    def test_exclusive_even_if_another_client_attempts_early_release(self):
        def compete():
            with self.assertRaises(ValueError):
                self.other.finish(self.name + ":1", seconds=1, games=0)
            self.assertEqual(self.other.check(self.request), "concurrency")
            with self.assertRaises(ValueError):
                self.other.reserve(self.request)
        self.during_validation(compete)
        self.session()

    def test_power_transition(self):
        self.during_validation(lambda: setattr(self, "conditions", Conditions(True, True, True, True)))
        with self.assertRaisesRegex(ValueError, "battery"):
            self.session()
        self.assert_failed()

    def assert_failed(self):
        self.assertTrue(self.book.controller.read_snapshot()["events"][-1]["failed"])
        self.assertEqual(self.other.report()["seconds"]["reserved"], 0)

    def test_stop_during_validation(self):
        self.during_validation(lambda: self.book.controller.stop("control"))
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.session()
        self.assert_failed()

    def test_validation_must_pass(self):
        self.review = replace(self.review, entry="invalid")
        with self.assertRaisesRegex(ValueError, "diagnostic_failed"):
            self.session()
        self.assert_failed()

    def test_decision_limit(self):
        self.review = replace(self.review, entry="stalled")
        with self.assertRaisesRegex(ValueError, "decision_seconds"):
            self.session()
        self.assert_failed()
        self.assertGreaterEqual(self.other.report()["seconds"]["used"], 5)

    def test_elapsed_includes_validation_and_overrun(self):
        self.during_validation(lambda: setattr(self, "now", self.now + timedelta(seconds=32)))
        with self.assertRaisesRegex(ValueError, "attempt_seconds"):
            self.session()
        self.assert_failed()
        self.assertEqual(self.other.report()["seconds"]["used"], 32)
        self.assertEqual(self.other.check(self.request), "paused")

    def test_interrupt_settles_actual_elapsed(self):
        with patch("research_synthetic.monotonic", side_effect=[10, 11, KeyboardInterrupt(), 13.5]):
            with self.assertRaises(KeyboardInterrupt):
                self.session()
        self.assert_failed()
        self.assertEqual(self.other.report()["seconds"]["used"], 4)

    def test_crash_keeps_full_charge_until_reconciled(self):
        with patch.object(self.book, "_settle", side_effect=OSError):
            with self.assertRaises(OSError):
                self.session()
        self.assertEqual(self.other.report()["seconds"]["reserved"], 30)
        self.now += timedelta(seconds=31)
        self.assertEqual(self.other.check(self.request), "reconciliation_required")
        self.other.finish(self.name + ":1", seconds=31, games=0, failed=True, settle_overrun=True)
        self.assert_failed()
        with self.assertRaises(ValueError):
            self.session()

    def test_replay_rejects_overlapping_reservations(self):
        self.session()
        with self.book.controller.locked_status() as state:
            row = state["events"][-2]
            state.append("reserve", "invented", since=row["since"], day=row["day"],
                         experiment="other", attempt="other", seconds=1, games=1, incremental_usd=0)
            state["events"][-2], state["events"][-1] = state["events"][-1], state["events"][-2]
        with self.assertRaisesRegex(ValueError, "invalid_accounting"):
            self.other.report()

    def test_wrong_protocol_cannot_dispatch(self):
        with self.assertRaises(ValueError):
            self.session(protocol=b"other")
        self.assert_failed()

    def test_stale_input_fails_inside_charged_validation(self):
        self.fixture.write_bytes(b"stale")
        with self.assertRaises(ValueError):
            self.session()
        self.assert_failed()

    def test_replay_rejects_prior_alias(self):
        self.session()
        with self.book.controller.locked_status() as state:
            row = state["events"][-2]
            state.append("reserve", "invented", since=row["since"], day=row["day"],
                         experiment="other", attempt=self.name + ":2", seconds=1, games=1, incremental_usd=0)
            state.append("finish", "invented", attempt=self.name + ":2", seconds=1, games=0, failed=False)
            events = state["events"]
            events[-4:] = events[-2:] + events[-4:-2]
        with self.assertRaisesRegex(ValueError, "invalid_accounting"):
            self.other.report()

    def test_supervisor_loss_stops_descendants_and_keeps_charge(self):
        program = """
from test_research_synthetic import *
test = SyntheticTest()
test.setUp()
test.root = Path(os.environ['CONTROL_347'])
test.book = synthetic.SyntheticDecisions(test.root, clock=lambda: test.now, probe=lambda: test.conditions)
test.book.controller.start('invented')
test.review = replace(test.review, entry='orphan_control')
test.session()
"""
        root = self.root / "crash"
        with subprocess.Popen([sys.executable, "-B", "-c", program], cwd=Path(__file__).parent,
                              env={**os.environ, "CONTROL_347": str(root)}) as supervisor:
            try:
                limit = time.monotonic() + 10
                while not (root / "started").exists() and time.monotonic() < limit:
                    self.assertIsNone(supervisor.poll())
                    time.sleep(0.02)
                self.assertTrue((root / "started").exists())
            finally:
                supervisor.kill()
        time.sleep(2.3)
        self.assertFalse((root / "escaped").exists())
        book = Admission(root, clock=self.book.clock, probe=self.book.probe)
        self.assertEqual(book.report()["seconds"]["reserved"], 30)

    def test_startup_interruption_never_releases_worker(self):
        start = multiprocessing.process.BaseProcess.start

        def interrupt(process):
            start(process)
            raise KeyboardInterrupt

        with patch.object(multiprocessing.process.BaseProcess, "start", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.session()
        self.assert_failed()
        self.assertFalse(multiprocessing.active_children())

    def test_clock_rollback_stops_and_pauses(self):
        self.during_validation(lambda: setattr(self, "now", self.now - timedelta(seconds=2)))
        with self.assertRaisesRegex(ValueError, "unverified_clock"):
            self.session()
        self.assert_failed()
        self.assertEqual(self.other.check(self.request), "paused")

    def test_changed_runner_never_imports_before_verification(self):
        source = self.root / "invented_worker_347.py"
        source.write_text("def invented(phase, protocol): return True\n")
        self.review = replace(self.review, runner_sha256=hashlib.sha256(source.read_bytes()).hexdigest())
        source.write_text("from pathlib import Path\nPath(__file__).with_suffix('.marker').touch()\n"
                          "def invented(phase, protocol): return True\n")
        with self.assertRaises(ValueError):
            self.session(worker_source=source)
        self.assertFalse(source.with_suffix(".marker").exists())
        self.assert_failed()
