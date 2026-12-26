"""Local research queue. No runner, workflow binding or scheduler access."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from experiment_records import validate_record


def _checksum(events):
    payload = json.dumps(events, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(payload).hexdigest()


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
        elif event["action"] == "evidence":
            self["experiments"][event["experiment_id"]]["evidence"].append(event["reference"])
        elif event["action"] == "recovery":
            if event["retry"]:
                item = self["experiments"][event["experiment_id"]]
                identity, number = item["attempt_id"].split(":")
                item["attempt_id"] = f"{identity}:{int(number) + 1}"
        elif event["action"] not in {"reserve", "finish"}:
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
            lock.seek(0, os.SEEK_END)
            try:
                journal = json.loads(self.history.read_text())
            except FileNotFoundError:
                if lock.tell() or (self.root / "queue.sqlite").exists():
                    raise ValueError("Missing research journal, restore from backup")
                self._commit([])
                events = []
            else:
                events = journal.get("events") if isinstance(journal, dict) else None
                if (not isinstance(events, list) or journal.get("version") != 1
                        or journal.get("sha256") != _checksum(events)):
                    raise ValueError("Invalid research journal, restore from backup")
            if not lock.tell():
                lock.write("initialized")
                lock.flush()
                os.fsync(lock.fileno())
            state = _Transaction(events)
            yield state
            if len(state["events"]) != len(events):
                self._commit(state["events"])

    def _commit(self, events):
        # A crash leaves either the entire prior journal or the entire new journal.
        with tempfile.NamedTemporaryFile(dir=self.root, mode="w", delete=False) as stream:
            pending = Path(stream.name)
            try:
                json.dump({"version": 1, "events": events, "sha256": _checksum(events)}, stream, allow_nan=False)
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

    def link_evidence(self, experiment_id, attempt_id, reference, reason):
        with self.locked_status() as state:
            item = state["experiments"].get(experiment_id)
            if not item or attempt_id != item["attempt_id"]:
                raise ValueError("Unknown or stale attempt")
            if not isinstance(reference, str) or not reference.strip():
                raise ValueError("Evidence reference required")
            if reference not in item["evidence"]:
                state.append("evidence", reason, experiment_id=experiment_id,
                             attempt_id=attempt_id, reference=reference)
            return dict(state)

    def rebuild(self):
        """Publish a disposable read-only snapshot for analysis."""
        with self.locked_status() as state, tempfile.TemporaryDirectory(dir=self.root) as tmp:
            snapshot = Path(tmp) / "queue.sqlite"
            with closing(sqlite3.connect(snapshot)) as db, db:
                db.execute("CREATE TABLE experiments (experiment_id TEXT PRIMARY KEY, attempt_id TEXT, plan TEXT, evidence TEXT)")
                db.executemany("INSERT INTO experiments VALUES (?, ?, ?, ?)", (
                    (key, item["attempt_id"], json.dumps(item["plan"]), json.dumps(item["evidence"]))
                    for key, item in state["experiments"].items()
                ))
                db.execute("CREATE TABLE events (sequence INTEGER PRIMARY KEY, action TEXT, event TEXT)")
                db.executemany("INSERT INTO events(action, event) VALUES (?, ?)", (
                    (event["action"], json.dumps(event)) for event in state["events"]
                ))
            os.replace(snapshot, self.root / snapshot.name)
            return dict(state)
