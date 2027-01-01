import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from job_identity import JobRecord, ProcessIdentity, diagnose


class JobIdentityTests(unittest.TestCase):
    def test_only_the_same_process_is_running(self):
        for execution in ("test-1", "research-2"):
            process = ProcessIdentity(42, "start-A")
            job = JobRecord(execution, process)
            for observed, expected in (
                (ProcessIdentity(42, "start-A"), "running"),
                (ProcessIdentity(42, "start-B"), "unknown"),
                (ProcessIdentity(43, "start-A"), "unknown"),
                (None, "unknown"),
            ):
                with self.subTest(execution=execution, observed=observed):
                    self.assertEqual(diagnose(execution, job, observed).status, expected)

    def test_stale_execution_cannot_inherit_a_live_process(self):
        for execution in ("test-1", "research-2"):
            with self.subTest(execution=execution):
                job = JobRecord(execution, ProcessIdentity(42, "start-A"))
                self.assertEqual(diagnose("other", job, job.process).status, "stale")

    def test_recorded_exit_determines_result_only_for_its_execution(self):
        for execution in ("test-1", "research-2"):
            for code, expected in ((0, "success"), (7, "failure")):
                with self.subTest(execution=execution, code=code):
                    job = JobRecord(execution, ProcessIdentity(42, "start-A"), exit_code=code)
                    self.assertEqual(diagnose(execution, job, None).status, expected)
                    self.assertEqual(diagnose("other", job, None).status, "stale")

    def test_missing_logs_are_reported_separately_from_job_status(self):
        for execution in ("test-1", "research-2"):
            for available in (True, False):
                with self.subTest(execution=execution, available=available):
                    process = ProcessIdentity(42, "start-A")
                    job = JobRecord(execution, process, logs_available=available)
                    result = diagnose(execution, job, process)
                    self.assertEqual(result.status, "running")
                    self.assertEqual(result.missing_logs, not available)
                    self.assertEqual(diagnose(execution, job, None).status, "unknown")
