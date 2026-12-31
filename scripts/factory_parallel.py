"""Explicitly independent preparation on one reviewed roster. No measurement here."""
from datetime import datetime, timezone
import re
import subprocess

import factory
import factory_dispatch as events
import factory_research as bridge
from research_execution import local_conditions
from research_resources import resource_blockers


def power():
    try:
        return "battery" if local_conditions(bridge.ROOT).on_battery else "AC"
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "unknown"


def owners(config):
    """The comparison uses a pinned, read-only revision. Only preparations own files."""
    group = config["independent"]
    entries = list(config["tickets"])
    if group.get("comparison") is not None:
        first = entries.pop(0)
        if first["number"] != group["comparison"] or "comparison" not in first:
            raise ValueError("Expected the reviewed leading comparison")
    specs = group["preparations"]
    if not 1 <= len(specs) <= 3 or [s["number"] for s in specs] != [e["number"] for e in entries]:
        raise ValueError("Every independent ticket must be reviewed together")
    claimed = set()
    for spec, entry in zip(specs, entries):
        paths = spec["paths"]
        if (type(spec["number"]) is not int or entry["kind"] != "engineering" or entry.get("auto_merge_files") or "retro" in entry
                or type(entry["number"]) is not int or entry["number"] <= 0
                or not entry["scope"].strip() or not isinstance(paths, list) or not paths
                or not re.fullmatch("[a-f0-9]{64}", spec["ticket_sha256"])):
            raise ValueError("Expected owner-reviewed preparation")
        for path in paths:
            if (not re.fullmatch(r"(?:ml/(?:tests/)?[a-z0-9_]+\.py|docs/ai/[a-z0-9-]+\.md)", path)
                    or path in claimed):
                raise ValueError("Unsafe or overlapping preparation paths")
            claimed.add(path)
    return {spec["number"]: spec for spec in specs}


def measurement(entry, ticket, parent):
    """Allow light drafts on battery, never past a stop, invalid permit or uncertain attempt."""
    if not bridge.matches_ticket(ticket, entry):
        return "hold"
    controller = bridge.Controller(bridge.PRIVATE)
    job = dict(ticket=entry["number"], binding=bridge.binding(parent, entry))
    try:
        pair = bridge.plans(controller, entry)
        state = bridge.authorize(controller, job)
        conditions = local_conditions(controller.root)
        blockers = resource_blockers(state, datetime.now(timezone.utc), conditions)
        if set(blockers) - {"battery"}:
            return "hold"
        for exp, plan in pair.items():
            if exp in state["experiments"]:
                item = bridge.verify_arm(state, exp, plan, entry)
                if item["evidence"] or any(e.get("attempt") == exp + ":1" for e in state["events"]):
                    return "hold"
        if not bridge.eligible(ticket, parent, entry):
            return "blocked"
        # Require enough permit lifetime for the entire unstarted comparison.
        bridge.authorize(controller, job, sum(p["budget"]["compute_seconds"] for p in pair.values()))
        return "battery" if conditions.on_battery else "AC"
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
        return "hold"


def select(config, main, details, review_id):
    """Return None only after delivery of every group member."""
    parent = config.get("milestone_ticket")
    hold = dict(task="hold", main=main)
    try:
        specs = owners(config)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return hold
    if (type(parent) is not int or parent <= 0 or parent in specs
            or factory.gh("issue", "view", str(parent), "-R", factory.PROJECT,
                          "--json", "state")["state"] != "OPEN"):
        return hold
    pending, ready, drafts, blocked = [], [], [], []
    supply = power()
    wake = None
    for entry in config["tickets"]:
        n = entry["number"]
        ticket = factory.gh("issue", "view", str(n), "-R", factory.PROJECT, "--json",
                            "number,url,state,stateReason,labels,blockedBy,assignees,"
                            "closedByPullRequestsReferences,title,body")
        if ticket["number"] != n:
            return hold
        if n in specs and not bridge.matches_ticket(ticket, specs[n]):
            return dict(hold, ticket=n, request=parent)
        if ticket["state"] == "CLOSED":
            if ticket["stateReason"] != "COMPLETED":
                return hold
            gate = factory.completion_gate(entry, ticket, main)
            if gate:
                # Planning owns creator-test and evidence-gap markers and linked tickets.
                if gate in ("creator-test", "evidence-gap"):
                    return dict(task=gate, main=main, ticket=n)
                return dict(task=gate, main=main, ticket=n, request=parent)
            continue
        if n not in specs:
            status = measurement(entry, ticket, parent)
            if status == "hold":
                return dict(hold, ticket=n, request=parent)
            if status == "blocked":
                blocked.append(n)
                continue
            if status == "AC" and config["independent"].get("wake_comparison") is True:
                wake = dict(task="wake-comparison", ticket=n, main=main,
                            binding=bridge.binding(parent, entry))
                if events.claimed(wake):
                    wake = None
                    blocked.append(n)
                    continue
            pending.append(n)
            if status != "AC":
                supply = status
            continue
        spec = specs[n]
        if ticket["state"] != "OPEN":
            return hold
        job = factory.engineering(entry, ticket, main, "work", True, True, review_id)
        pr = job.get("pr_details")
        if pr and (len(pr["files"]) != pr["changedFiles"] or not pr["files"] or any(
                f["path"] not in spec["paths"] or f["changeType"] not in ("ADDED", "MODIFIED")
                for f in pr["files"])):
            return dict(hold, ticket=n, request=parent)
        if job["task"] == "independent-review-for-owner":
            marker = f'<!-- hex-review:{job["pr"]}:{main}:{job["head"]} -->'
            if any(c["body"].startswith(marker) for c in factory.owner_comments(job["pr"])):
                blocked.append(n)
                continue
        if not details:
            job.pop("ticket_details", None)
            job.pop("pr_details", None)
        job["paths"] = spec["paths"]
        if job["task"] in ("hold", "refresh", "blocked") or events.claimed(job):
            blocked.append(n)
        elif job["task"] in ("waiting", "check-ci", "preview-review"):
            pending.append(n)
        else:
            ready.append(job)
            if job["task"] == "implement":
                drafts.append(dict(job, task="prepare", title=ticket["title"], body=ticket["body"]))
    if not (ready or pending or blocked):
        return None
    if supply == "unknown":
        return dict(hold, power=supply)
    if wake and supply == "AC":
        result = wake
    elif supply == "AC" and ready:
        result = ready[0]
        drafts = [d for d in drafts if d["ticket"] != result["ticket"]]
    elif ready or pending:
        result = dict(task="standby", main=main)
    else:
        result = dict(hold, request=parent, blocked=blocked)
    return dict(result, preparations=drafts, power=supply)
