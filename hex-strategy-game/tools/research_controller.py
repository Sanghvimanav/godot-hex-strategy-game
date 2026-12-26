"""Local research queue. No runner, workflow binding or scheduler access."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from experiment_records import validate_record


class _Transaction(dict):
    def __init__(self, events):
        super().__init__(mode="idle", experiments={}, events=[])
        self.previous = "idle"
        for event in events:
            self.apply(event)

    def apply(self, event):
        if event["action"] == "queue":
            self["experiments"][event["experiment_id"]] = {
                "plan": event["plan"], "attempt_id": event["attempt_id"], "evidence": []
            }
        elif event["action"] in {"pause", "stop", "resume", "start"}:
            if self["mode"] in {"running", "idle"}:
                self.previous = self["mode"]
            self["mode"] = event["mode"]
        elif event["action"] == "recovery":
            if event["retry"]:
                item = self["experiments"][event["experiment_id"]]
                identity, number = item["attempt_id"].split(":")
                item["attempt_id"] = f"{identity}:{int(number) + 1}"
        else:
            raise ValueError("Unknown queue event")
        self["events"].append(event)

    def append(self, action, reason, **details):
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("reason required")
        self.apply(dict(action=action, reason=reason, at=datetime.now(timezone.utc).isoformat(), **details))


    def pause(self, reason):
        if self["mode"] in {"idle", "running"}:
            self.append("pause", reason, mode="paused")

    def record_recovery(self, experiment_id, attempt_id, reason, data, *, retry=False):
        """Extension for recovery, which verifies worker loss and reconciles evidence."""
        item = self["experiments"].get(experiment_id)
        if not item or item["attempt_id"] != attempt_id:
            raise ValueError("Unknown or stale attempt")
        if retry and (self["mode"] != "running" or item["plan"]["allow_retry"] is not True):
            raise ValueError("Retry blocked by controller or plan")
        self.append("recovery", reason, experiment_id=experiment_id, attempt_id=attempt_id,
                    data=data, retry=retry)


class Controller:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.history = self.root / "queue.json"

    @contextmanager
    def locked_status(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.root / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            events = []
            if self.history.exists():
                journal = json.loads(self.history.read_text())
                if journal["version"] != 1:
                    raise ValueError("Unknown queue version")
                events = journal["events"]
            state = _Transaction(events)
            yield state
            if len(state["events"]) != len(events):
                self._commit(state["events"])

    def _commit(self, events):
        # A crash leaves either the entire prior journal or the entire new journal.
        with tempfile.NamedTemporaryFile(dir=self.root, mode="w", delete=False) as stream:
            pending = Path(stream.name)
            try:
                json.dump({"version": 1, "events": events}, stream, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(pending, self.history)
                directory = os.open(self.root, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                pending.unlink(missing_ok=True)

    def status(self):
        with self.locked_status() as state:
            return dict(state)

    def queue(self, plan, reason):
        identity = validate_record(plan["record"])["experiment_id"]
        with self.locked_status() as state:
            if identity not in state["experiments"]:
                state.append("queue", reason, experiment_id=identity, attempt_id=identity + ":1", plan=plan)
            return dict(state)

    def start(self, reason):
        with self.locked_status() as state:
            if state["mode"] == "idle":
                state.append("start", reason, mode="running")
            elif state["mode"] != "running":
                raise ValueError("Explicit resume required")
            return dict(state)

    def pause(self, reason):
        with self.locked_status() as state:
            state.pause(reason)
            return dict(state)

    def stop(self, reason):
        with self.locked_status() as state:
            if state["mode"] != "stopped":
                state.append("stop", reason, mode="stopped")
            return dict(state)

    def resume(self, reason):
        with self.locked_status() as state:
            if state["mode"] in {"paused", "stopped"}:
                state.append("resume", reason, mode=state.previous)
            return dict(state)
