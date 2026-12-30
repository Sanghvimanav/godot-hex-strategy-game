"""Read-only gh adapter. Writes have separate, single-attempt call sites."""
from contextvars import ContextVar
from functools import wraps
import json
import re
import subprocess
import sys
import time


def operation(args):
    if args[:2] in (("issue", "view"), ("pr", "view"), ("pr", "list")):
        return " ".join(args[:3] if args[1] == "view" else args[:2])
    if args[:2] == ("api", "graphql"):
        if (len(args) == 6 and args[2] == "-f" and args[3].startswith("query=query(")
                and not re.search(r"\bmutation\b", args[3]) and args[4] == "-F"
                and re.fullmatch(r"number=\d+", args[5])):
            return "graphql " + args[5]
    elif args[:1] == ("api",):
        # Only GET forms used by this factory. Field flags imply POST in gh.
        rest = args[1:]
        if rest[:2] == ("--paginate", "--slurp"):
            rest = rest[2:]
        if (rest and rest[0].startswith(("repos/", "user")) and
                rest[1:] in ((), ("--jq", ".sha | @json"),
                             ("-H", "Accept: application/vnd.github.raw+json"))):
            return "GET " + rest[0].partition("?")[0]
    raise ValueError("Expected a supported read-only GitHub operation")


def classify(exc):
    if isinstance(exc, subprocess.TimeoutExpired):
        return True, "timeout after 45s"
    # Never print arbitrary server text, headers, query strings or payloads.
    message = exc.stderr or ""
    status = re.search(r"\bHTTP(?:/\d(?:\.\d)?)?\s+(\d{3})\b", message, re.I)
    if status:
        code = int(status[1])
        return code in (408, 429, 500, 502, 503, 504), f"HTTP {code}"
    for reason in ("error connecting to api.github.com", "no such host", "connection reset",
                   "connection refused", "timeout", "timed out", "unexpected eof",
                   "temporary failure in name resolution", "network is unreachable"):
        if reason in message.lower():
            return True, reason
    return False, "unclassified CLI error"


_group = ContextVar("github_read_group", default=False)


class ReadFailure(RuntimeError):
    def __init__(self, label, transient, reason, code):
        super().__init__(f"GitHub {label} exit={code}: {reason}")
        self.transient = transient


def verified_reads(check):
    """Restart the outermost read-only check. Never wrap a claim or a write."""
    @wraps(check)
    def verify(*args, **kwargs):
        if _group.get():
            return check(*args, **kwargs)
        token = _group.set(True)
        try:
            for attempt in range(1, 4):
                try:
                    return check(*args, **kwargs)
                except ReadFailure as exc:
                    detail = f"{exc} attempt {attempt}/3"
                    if not exc.transient or attempt == 3:
                        print(detail + " (stopped)", file=sys.stderr)
                        raise
                    delay = 2 ** (attempt - 1)
                    print(f"{detail} (retry in {delay}s)", file=sys.stderr)
                    time.sleep(delay)
        finally:
            _group.reset(token)
    return verify


@verified_reads
def read_json(*args):
    label = operation(args)
    try:
        raw = subprocess.check_output(["gh", *args], text=True, stderr=subprocess.PIPE,
                                      timeout=45)
        return json.loads(raw)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        transient, reason = classify(exc)
        raise ReadFailure(label, transient, reason, getattr(exc, "returncode", "timeout")) from None
    except (UnicodeError, json.JSONDecodeError):
        raise ReadFailure(label, False, "invalid JSON response", 0) from None
