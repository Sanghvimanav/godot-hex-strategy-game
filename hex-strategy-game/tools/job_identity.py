"""Classify invented job records using only the supplied evidence."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    start_id: str


@dataclass(frozen=True)
class JobRecord:
    execution_id: str
    process: ProcessIdentity
    exit_code: int | None = None
    logs_available: bool = True


@dataclass(frozen=True)
class Diagnosis:
    status: str
    missing_logs: bool | None


def diagnose(execution_id: str, job: JobRecord, observed: ProcessIdentity | None) -> Diagnosis:
    """Ignore stale evidence. Only a recorded exit can establish success."""
    if execution_id != job.execution_id:
        return Diagnosis("stale", None)
    if job.exit_code is not None:
        status = "success" if job.exit_code == 0 else "failure"
    else:
        status = "running" if observed == job.process else "unknown"
    return Diagnosis(status, missing_logs=not job.logs_available)
