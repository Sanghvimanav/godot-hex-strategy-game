"""One supervised #342 session. No CLI or approval source.

The trusted caller must independently authenticate the three reviews over the
same immutable checkout, entry point, protocol and #342 receipt. Never build
Review from the candidate or live inputs. Supply the freshly verified revision.
The reviewed top-level worker owns observation through capture for each decision,
returns True only on success and keeps evidence in its private session directory.
Use a standalone worker file separate from the trusted launcher. Never import it
in the launcher, detach descendants or perform work on import.
"""
import hashlib
import math
import multiprocessing
import os
import signal
from dataclasses import asdict, dataclass
from multiprocessing.connection import wait
from pathlib import Path
from time import monotonic

from research_resources import Admission, DIAGNOSTIC, Request, _Ledger, diagnostic_history, diagnostic_request

GAME = Path(__file__).resolve().parents[1]
FIXTURES = {
    GAME / "tests/test_vanguard_depth.gd": "7369fda0575394f3308c54dbd529bd6c512203a67b45c31fa4f6bf2c6c9253c1",
    GAME / "tools/refinement_evidence.gd": "c24c808e1e92fe6f35392a7242b662c3cbe898ac04b7f78a2cb614427a9b3938",
    GAME / "tools/tactical_targets.gd": "136eac32b6940f037df28cb63d885b9afe27bfda18c200b2783bef694b19c199",
    GAME / "tools/vanguard_depth.gd": "e513578796f863f2eaff02de753af5509aa87a93b2a13c66eddfa2917859d3e0",
}
DECISIONS = tuple(f"{case}:{capture}" for case in ("zerg-fog", "zerg-command", "terran")
                  for capture in ("off", "on"))


@dataclass(frozen=True)
class Review:
    revision: str
    protocol_sha256: str
    runner_sha256: str
    entry: str
    standards: bool
    spec: bool
    scientific: bool


def _verified_bytes(path, expected):
    if path.resolve() != path or not path.is_file():
        raise ValueError("stale_input")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("stale_input")
    return data


def _work(source, phase, review, fixtures, protocol, receipt):
    if hashlib.sha256(protocol).hexdigest() != review.protocol_sha256:
        return
    try:
        for path, digest in fixtures.items():
            _verified_bytes(path, digest)
        # Spawn receives only inert inputs. Loading a callable by name would
        # import unchecked source (or cached bytecode) before verification.
        data = _verified_bytes(source, review.runner_sha256)
        namespace = {"__name__": "common_reply_worker", "__file__": str(source)}
        exec(compile(data, str(source), "exec"), namespace)
        worker = namespace.get(review.entry)
        if not callable(worker) or worker(phase, protocol) is not True:
            return
        _verified_bytes(source, review.runner_sha256)
        for path, digest in fixtures.items():
            _verified_bytes(path, digest)
    except (ValueError, OSError):
        return
    receipt.send_bytes(b"pass")


def _guard(start_gate, deadline, args):
    """Own a new process group. Outlive the supervisor long enough to reap its work."""
    os.setsid()
    owner = multiprocessing.parent_process().sentinel
    with start_gate:
        start_gate.send_bytes(b"ready")
        if start_gate not in wait([owner, start_gate], max(0, deadline - monotonic())):
            return
        try:
            if start_gate.recv_bytes() != b"start":
                return
        except EOFError:
            return
    if monotonic() >= deadline or wait([owner], 0):
        return
    child = multiprocessing.get_context("spawn").Process(target=_work, args=args)
    child.start()
    ready = wait([owner, child.sentinel], max(0, deadline - monotonic()))
    if owner in ready or child.sentinel not in ready:
        os.killpg(os.getpgrp(), signal.SIGKILL)
    child.join()
    if child.exitcode:
        raise SystemExit(1)


class SyntheticDecisions(Admission):
    def session(self, review, *, protocol, revision, seconds, worker_source):
        request = Request(DIAGNOSTIC, DIAGNOSTIC + ":1", seconds, 0, 0)
        if (type(review) is not Review or type(protocol) is not bytes or not protocol
                or type(revision) is not str or revision != review.revision
                or type(worker_source) is not type(GAME) or not worker_source.is_absolute()
                or not diagnostic_request(request, asdict(review))):
            raise ValueError("invalid_diagnostic")
        sample = self._sample()
        with self.controller.locked_status() as state:
            if state["mode"] != "running" or state.get("simulation") or state.get("schedule"):
                raise ValueError("inactive_diagnostic")
            ledger = _Ledger(state["events"], self.clock())
            if ledger.open or DIAGNOSTIC in state["experiments"] or any(
                    diagnostic_history(e) for e in state["events"]):
                raise ValueError("duplicate_or_busy")
            since = ledger.now
            start = monotonic()
            reason = self._admit_locked(state, request, sample, reserve=True, compute_only=True,
                                        diagnostic=asdict(review))
        if reason:
            raise ValueError(reason)

        failed = True
        try:
            for phase in ("validate", *DECISIONS, "verify"):
                self._checkpoint(request, start)
                self._phase(worker_source, phase, review, protocol, request, start)
            self._checkpoint(request, start)
            failed = False
        finally:
            self._settle(request, start, since, failed)

    def _settle(self, request, start, since, failed):
        with self.controller.locked_status() as state:
            elapsed = monotonic() - start
            wall = (self.clock() - since).total_seconds()
            used = max(1, math.ceil(max(elapsed, wall)))
            reason = None
            if wall < 0 or elapsed < 0:
                reason = "unverified_clock"
                state.pause(reason)
            elif used > request.seconds:
                reason = "attempt_seconds"
            elif state["mode"] != "running":
                reason = state["mode"]
            self._finish_locked(state, request.attempt, used, 0, failed or bool(reason), True,
                                diagnostic_owner=True)
        if reason and not failed:
            raise ValueError(reason)

    def _checkpoint(self, request, start):
        reason = self.poll(request.attempt)
        if reason or monotonic() - start >= request.seconds:
            raise ValueError(reason or "attempt_seconds")

    def _phase(self, source, phase, review, protocol, request, start):
        deadline = start + request.seconds
        if phase in DECISIONS:
            deadline = min(deadline, monotonic() + 5)

        def check_deadline():
            if monotonic() >= deadline:
                raise ValueError("decision_seconds" if phase in DECISIONS else "attempt_seconds")

        context = multiprocessing.get_context("spawn")
        reader, writer = context.Pipe(duplex=False)
        gate, trigger = context.Pipe()
        with reader, writer, gate, trigger:
            args = (source, phase, review, FIXTURES, protocol, writer)
            child = context.Process(target=_guard, args=(gate, deadline, args))
            try:
                child.start()
                # Never release a worker until its handle is available for cleanup.
                gate.close()
                writer.close()
                armed = False
                while child.is_alive():
                    if not armed and trigger.poll():
                        if trigger.recv_bytes() != b"ready":
                            raise ValueError("guard_failed")
                        trigger.send_bytes(b"start")
                        trigger.close()
                        armed = True
                    child.join(max(0, min(0.2 if armed else 0.02, deadline - monotonic())))
                    check_deadline()
                    self._checkpoint(request, start)
                check_deadline()
                try:
                    passed = not child.exitcode and reader.poll() and reader.recv_bytes() == b"pass"
                except EOFError:
                    passed = False
                if not passed:
                    raise ValueError("diagnostic_failed")
            finally:
                trigger.close()
                if child.pid:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except PermissionError:
                        # Darwin can report EPERM while the watchdog's group
                        # kill is already in flight. Require proof of SIGKILL.
                        child.join(1)
                        if child.exitcode != -signal.SIGKILL:
                            raise
                    except ProcessLookupError:
                        if child.is_alive():
                            child.kill()
                    child.join()
                child.close()
