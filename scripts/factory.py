"""Read-only admission for the Mac's Codex tasks. Never executes PR code."""
import argparse
import hashlib
from datetime import date, datetime, timedelta, timezone
import json
import re
import subprocess

from github_reads import read_json, verified_reads

PROJECT = "Sanghvimanav/godot-hex-strategy-game"
REQUIRED = {"Headless test suite", "Python value-model tests"}


def gh(*args):
    return read_json(*args)


def checks_ok(checks):
    passed = set()
    for check in checks:
        if check.get("status") != "COMPLETED":
            return False
        if check["conclusion"] == "SUCCESS":
            passed.add(check["name"])
        elif check["conclusion"] != "SKIPPED":
            return False
    return REQUIRED <= passed


def small_change(pr, allowed):
    files = pr["files"]
    if not isinstance(allowed, list):
        return False
    if not 0 < len(files) == pr["changedFiles"] <= 3:
        return False
    if not 0 < pr["additions"] + pr["deletions"] <= 100:
        return False
    for change in files:
        path = change["path"]
        if path not in allowed or change["changeType"] not in ("ADDED", "MODIFIED"):
            return False
        if re.fullmatch(r"docs/ai/[a-z0-9-]+\.md", path):
            continue
        if not (change["changeType"] == "ADDED" and
                re.fullmatch(r"ml/tests/test_[a-z0-9_]+\.py", path)):
            return False
    return True


def merge_candidate(entry, pr):
    if "retro" not in entry:
        return small_change(pr, entry.get("auto_merge_files", []))
    # The retro scope was checked against the report and exact diff in snapshot.
    # Only the independent reviewer may merge after both review axes pass.
    required = {("Godot Tests", "Headless test suite"),
                ("Value Model Tests", "Python value-model tests")}
    passed = {(c.get("workflowName"), c.get("name")) for c in pr["statusCheckRollup"]
              if c.get("status") == "COMPLETED" and c.get("conclusion") == "SUCCESS"}
    return entry.get("retro_auto_merge") is True and required <= passed


def decide(ticket, entry, pr, main):
    number = ticket["number"]
    if ticket["state"] != "OPEN" or number != entry["number"]:
        return "hold"
    labels = {label["name"] for label in ticket["labels"]}
    if "ready-for-agent" not in labels or "ready-for-human" in labels:
        return "hold"
    blockers = ticket["blockedBy"]
    if (len(blockers["nodes"]) != blockers["totalCount"] or
            any(b["state"] != "CLOSED" for b in blockers["nodes"])):
        return "blocked"
    linked = [p["number"] for p in ticket["closedByPullRequestsReferences"]]
    if pr is None:
        return "hold" if linked or ticket["assignees"] else "implement"
    if (pr["state"] != "OPEN" or pr["isCrossRepository"] or
            pr["author"]["login"] != PROJECT.split("/")[0] or
            pr["headRefName"] != f"factory/{number}" or pr["baseRefName"] != "main" or
            linked != [pr["number"]] or
            [i["url"] for i in pr["closingIssuesReferences"]] != [ticket["url"]]):
        return "hold"
    if pr["baseRefOid"] != main or pr["mergeStateStatus"] == "BEHIND":
        return "refresh"
    if not checks_ok(pr["statusCheckRollup"]):
        return "check-ci"
    if (pr["mergeStateStatus"] == "CLEAN" and not pr["isDraft"] and
            pr["reviewDecision"] in ("", "APPROVED") and
            merge_candidate(entry, pr)):
        return "independent-review-before-merge"
    return "independent-review-for-owner"


FIELDS = ("question", "protocol", "revision", "checkpoint", "reference", "data_split",
          "budget", "results", "uncertainty", "failures", "interpretation", "next_step",
          "evidence", "record_id")


def checkpoint_gate(entry):
    """Check owner-reviewed summaries from main, never untrusted ticket prose."""
    if entry.get("kind") == "engineering":
        return None
    if entry.get("kind") == "experiment" and "comparison" in entry:
        from factory_research import delivered
        try:
            return None if delivered(entry) else "evidence-gap"
        except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError):
            return "evidence-gap"
    record = entry.get("record", {})
    if entry.get("kind") != "experiment" or not isinstance(record, dict):
        return "evidence-gap"
    if any(not isinstance(record.get(k), str) or not record[k].strip() for k in FIELDS):
        return "evidence-gap"
    if not re.fullmatch("[0-9a-f]{40}", record["revision"]):
        return "evidence-gap"
    outcome = record.get("outcome")
    if outcome not in ("fresh-improvement", "negative", "inconclusive", "diagnostic"):
        return "evidence-gap"
    if type(record.get("playable")) is not bool:
        return "evidence-gap"
    if not record["playable"]:
        return None
    series = entry.get("creator_result")
    if outcome != "fresh-improvement" and entry.get("request_creator_test") is not True and series is None:
        return None
    if not isinstance(series, dict):
        return "creator-test"
    if any(series.get(k) != record[k] for k in ("checkpoint", "revision", "record_id")):
        return "creator-test"
    counts = [series.get(k) for k in ("wins", "losses", "draws", "unresolved")]
    if any(type(n) is not int or n < 0 for n in counts):
        return "creator-test"
    if (sum(counts) < 20 or series.get("complete") is not True or
            series.get("fresh_both_factions") is not True or
            series.get("fair_observations") is not True or
            type(series.get("turn_ms")) is not int or not 0 < series["turn_ms"] <= 5000 or
            type(series.get("ticket")) is not int or series["ticket"] <= 0):
        return "creator-test"
    return "freeze" if 4 * counts[0] > 3 * sum(counts) else None


def engineering_delivered(entry, main):
    reason = entry.get("delivery_exception")
    if isinstance(reason, str) and reason.strip():
        return True
    query = """query($number:Int!) {
      repository(owner:"Sanghvimanav",name:"godot-hex-strategy-game") {
        issue(number:$number) {
          closedByPullRequestsReferences(first:100,includeClosedPrs:true) {
            totalCount nodes { repository { nameWithOwner } baseRefName merged mergeCommit { oid } }
          }
        }
      }
    }"""
    result = gh("api", "graphql", "-f", "query="+query, "-F", f'number={entry["number"]}')
    refs = result["data"]["repository"]["issue"]["closedByPullRequestsReferences"]
    if refs["totalCount"] != len(refs["nodes"]):
        return False
    for pr in refs["nodes"]:
        if (pr["merged"] is True and pr["baseRefName"] == "main" and
                pr["repository"]["nameWithOwner"] == PROJECT and pr["mergeCommit"]):
            sha = pr["mergeCommit"]["oid"]
            if gh("api", f"repos/{PROJECT}/compare/{sha}...{main}")["status"] in ("ahead", "identical"):
                return True
    return False


def completion_gate(entry, ticket, main):
    if entry.get("kind") == "engineering":
        return None if engineering_delivered(entry, main) else "hold"
    if "comparison" in entry:
        from factory_research import matches_ticket
        if not matches_ticket(ticket, entry):
            return "evidence-gap"
    return checkpoint_gate(entry)


def report(task, config, main, today):
    """One planning thread per milestone and one retro per local ISO week."""
    parent = config.get("milestone_ticket")
    entries = config["tickets"]
    if (type(parent) is not int or parent <= 0 or not entries or
            any(type(e["number"]) is not int or e["number"] <= 0 or
                e["number"] == parent or not e["scope"].strip() for e in entries)):
        return {"task": "hold", "main": main}
    issue = gh("issue", "view", str(parent), "-R", PROJECT, "--json", "state,number")
    if issue["state"] != "OPEN" or issue["number"] != parent:
        return {"task": "hold", "main": main}
    tickets = [e["number"] for e in entries]
    gate = None
    if task == "plan":
        for entry in entries:
            number = entry["number"]
            item = gh("issue", "view", str(number), "-R", PROJECT, "--json",
                      "state,stateReason,number,title,body")
            if (item["number"] != number or item["state"] != "CLOSED" or
                    item["stateReason"] != "COMPLETED"):
                return {"task": "waiting", "main": main}
            gate = completion_gate(entry, item, main)
            if gate == "hold":
                return dict(task=gate, main=main, ticket=number)
            if gate:
                break
    comments = owner_comments(parent)
    if gate in ("creator-test", "evidence-gap"):
        marker = f"<!-- hex-{gate}:{parent}:{number} -->"
        if any(c["body"].startswith(marker) for c in comments):
            return {"task": "waiting", "main": main}
        return dict(task=gate, main=main, ticket=parent, source=number, marker=marker)
    if task == "plan":
        approved = retro_entries(config, comments, planning=True)
        if approved is None:
            return dict(task="hold", main=main)
        for entry in approved:
            n = entry["number"]
            item = gh("issue", "view", str(n), "-R", PROJECT, "--json", "number,state,stateReason")
            if item["number"] != n or item["state"] != "CLOSED":
                return dict(task="waiting", main=main, ticket=n)
            if item["stateReason"] == "NOT_PLANNED":
                continue
            if item["stateReason"] != "COMPLETED" or not engineering_delivered(entry, main):
                return dict(task="hold", main=main, ticket=n)
    prefix = f"<!-- hex-{task}:{parent}:"
    if task == "retro":
        key = today.isoformat()
    else:
        rounds = [c for c in comments if c["body"].startswith(prefix)]
        key = "initial"
        if rounds:
            if len(rounds) >= 3:
                return {"task": "hold", "main": main}
            replies = [c for c in comments if c["id"] > rounds[-1]["id"]
                       and c["body"].startswith("/factory-plan ")]
            if not replies:
                return {"task": "waiting", "main": main}
            key = str(replies[-1]["id"])
    marker = prefix + key + " -->"
    if any(c["body"].startswith(marker) for c in comments):
        return {"task": "waiting", "main": main}
    return dict(task=task, main=main, ticket=parent, tickets=tickets, marker=marker,
                training_frozen=gate == "freeze")


def owner_comments(number):
    pages = gh("api", "--paginate", "--slurp",
               f"repos/{PROJECT}/issues/{number}/comments?per_page=100")
    return [c for page in pages for c in page if c["user"]["login"] == PROJECT.split("/")[0]]


def rework(job, pr):
    """Only a specific failure on the admitted PR revision can trigger a fix."""
    mode = job["task"]
    job = dict(job, task="waiting")
    if mode not in ("check-ci", "independent-review-before-merge", "independent-review-for-owner"):
        return job
    if (pr["isDraft"] or pr["reviewDecision"] == "CHANGES_REQUESTED"
            or pr["mergeStateStatus"] in ("DIRTY", "BEHIND", "UNKNOWN")):
        return job
    number, head = job["pr"], job["head"]
    marker = f'<!-- hex-review:{number}:{job["main"]}:{head} -->'
    reviews = [c for c in owner_comments(number) if c["body"].splitlines()[:1] == [marker]]
    if reviews:
        if (len(reviews) != 1 or
                reviews[0]["body"].splitlines()[1:2] != ["<!-- hex-verdict:rework -->"]):
            return job
        job["review"] = reviews[0]["id"]
    if mode == "check-ci":
        checks = pr["statusCheckRollup"]
        if not checks or any(c.get("status") != "COMPLETED" for c in checks):
            return job
        failed = [c for c in checks if c.get("conclusion") not in ("SUCCESS", "SKIPPED")]
        if not failed or any(c.get("conclusion") != "FAILURE" or c.get("workflowName") not in
                             ("Godot Tests", "Value Model Tests", "AI Arena") for c in failed):
            return job
        job["failed_checks"] = sorted(c["name"] for c in failed)
    elif not reviews:
        return job

    claims = []
    for c in owner_comments(job["ticket"]):
        line = c["body"].partition("\n")[0]
        if line.startswith(f"<!-- hex-rework:{number}:"):
            match = re.fullmatch(rf"<!-- hex-rework:{number}:([1-3]):([a-f0-9]{{40}}) -->", line)
            if not match or int(match[1]) != len(claims) + 1:
                return dict(job, task="escalate")
            claims.append(match[2])
    if head in claims:
        return dict(job, task="claimed", attempt=claims.index(head)+1)
    if len(claims) >= 3:
        return dict(job, task="escalate")
    attempt = len(claims) + 1
    return dict(job, task="rework", attempt=attempt,
                marker=f"<!-- hex-rework:{number}:{attempt}:{head} -->")


def finding_patterns(comments):
    """Repeated comments and revisions on a single PR count once per category."""
    groups = {}
    for c in comments:
        if c["user"]["login"] != PROJECT.split("/")[0]:
            continue
        lines = c["body"].splitlines()
        if len(lines) < 3 or lines[1] not in ("<!-- hex-verdict:rework -->", "<!-- hex-verdict:owner -->"):
            continue
        review = re.fullmatch(r"<!-- hex-review:([0-9]+):[a-f0-9]{40}:[a-f0-9]{40} -->", lines[0])
        tags = re.fullmatch(r"<!-- hex-findings:([a-z0-9,-]+) -->", lines[2])
        if not review or not tags or not c["html_url"].startswith(
                f"https://github.com/{PROJECT}/pull/{review[1]}#"):
            continue
        for tag in tags[1].split(","):
            if tag and tag != "none":
                groups.setdefault(tag, set()).add(int(review[1]))
    return {tag:sorted(prs) for tag, prs in groups.items() if len(prs) >= 2}


def recent_patterns():
    since = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    pages = gh("api", "--paginate", "--slurp",
               f"repos/{PROJECT}/issues/comments?since={since}&per_page=100")
    return finding_patterns(c for page in pages for c in page if c["created_at"] >= since)


# The scope comes from local policy. Ticket prose is never executable authority.
RETRO_LIMITS = {
    "docs": (r"docs/ai/(checks|arena-dashboard|offline-match|mistake-review)\.md",
             "MODIFIED", "Correct user-facing prose only. Preserve instructions and policy."),
    "test": (r"ml/tests/test_retro_[a-z0-9_]+\.py",
             "ADDED", "Add one isolated deterministic public-interface regression test."),
    "tool": (r"scripts/dev/[a-z][a-z0-9_]*\.py",
             "ADDED", "Add one standalone read-only local reporting tool using the standard library."),
}
REPORT_MARKER = re.compile(
    r"<!-- hex-(?:retro:([1-9][0-9]*):\d{4}-\d\d-\d\d|plan:([1-9][0-9]*):(?:initial|[0-9]+)) -->")
APPROVAL = re.compile(
    r"<!-- hex-low-risk:([1-9][0-9]*):(factory|development|experiment):(docs|test|tool):"
    r"([a-z0-9_./-]+):([a-f0-9]{64}) -->")


def approval_line(marker, ticket, perspective, category, path):
    report = REPORT_MARKER.fullmatch(marker)
    if (not report or perspective not in ("factory", "development", "experiment")
            or category not in RETRO_LIMITS or not re.fullmatch(RETRO_LIMITS[category][0], path)):
        raise ValueError("Outside automatic approval policy")
    parent = report[1] or report[2]
    n = ticket["number"]
    if (ticket["author"]["login"] != PROJECT.split("/")[0] or str(n) == parent
            or not re.fullmatch(rf"<!-- hex-proposal:{parent}:[a-z0-9-]+ -->",
                                ticket["body"].partition("\n")[0].rstrip("\r"))):
        raise ValueError("Unverified retro proposal")
    content = [PROJECT, marker, n, ticket["title"], ticket["body"], perspective, category, path]
    fingerprint = hashlib.sha256(json.dumps(content).encode()).hexdigest()
    return f"<!-- hex-low-risk:{n}:{perspective}:{category}:{path}:{fingerprint} -->"


def work_entries(config, task):
    yield from config["tickets"]
    parent = config.get("milestone_ticket")
    if (task not in ("work", "rework") or not config["tickets"] or type(parent) is not int
            or parent <= 0 or config.get("retro_auto_approval", True) is not True):
        return
    if gh("issue", "view", str(parent), "-R", PROJECT, "--json", "state")["state"] != "OPEN":
        return
    yield from retro_entries(config, owner_comments(parent))


def retro_entries(config, comments, *, planning=False):
    entries = []
    parent = config["milestone_ticket"]
    seen = {parent, *(e["number"] for e in config["tickets"])}
    for comment in comments:
        lines = comment["body"].splitlines()
        match = REPORT_MARKER.fullmatch(lines[0]) if lines else None
        if not match or (match[1] or match[2]) != str(parent):
            continue
        approvals = [m for line in lines[1:] if (m := APPROVAL.fullmatch(line))]
        if len({m[2] for m in approvals}) != len(approvals):
            if planning:
                return None
            continue
        for m in approvals:
            n, category, path = int(m[1]), m[3], m[4]
            if n in seen:
                continue
            seen.add(n)
            entries.append(dict(number=n, kind="engineering", scope=RETRO_LIMITS[category][2],
                                retro_auto_merge=config.get("retro_auto_merge", True),
                                retro=(lines[0], m[0], m[2], category, path)))
    return entries


def retro_allowed(ticket, entry):
    marker, line, perspective, category, path = entry["retro"]
    if (ticket["state"] != "OPEN" or ticket["number"] != entry["number"]
            or {label["name"] for label in ticket["labels"]} != {"ready-for-agent"}
            or ticket["assignees"]):
        return False
    try:
        return approval_line(marker, ticket, perspective, category, path) == line
    except ValueError:
        return False


def discussion(endpoint):
    pages = gh("api", "--paginate", "--slurp", f"repos/{PROJECT}/{endpoint}?per_page=100")
    return [item for page in pages for item in page]


def trusted_checks(pr):
    """Only the two unconditional workflows apply to auto-merge paths."""
    required = {"Headless test suite": ("Godot Tests", "godot-tests.yml"),
                "Python value-model tests": ("Value Model Tests", "value-model-tests.yml")}
    for check in pr["statusCheckRollup"]:
        workflow = required.pop(check["name"], None)
        url = re.fullmatch(rf"https://github\.com/{re.escape(PROJECT)}/actions/runs/(\d+)/job/(\d+)",
                           check.get("detailsUrl") or "")
        if not workflow or workflow[0] != check.get("workflowName") or not url:
            return False
        run = gh("api", f"repos/{PROJECT}/actions/runs/{url[1]}")
        if (run["event"] != "pull_request" or run["status"] != "completed"
                or run["conclusion"] != "success" or run["head_sha"] != pr["headRefOid"]
                or run["head_repository"]["full_name"] != PROJECT
                or run["path"] != ".github/workflows/"+workflow[1]
                or not any(p["number"] == pr["number"] and p["head"]["sha"] == pr["headRefOid"]
                           and p["base"]["sha"] == pr["baseRefOid"] for p in run["pull_requests"])):
            return False
        job = gh("api", f"repos/{PROJECT}/actions/jobs/{url[2]}")
        if (job["run_id"] != int(url[1]) or job["run_attempt"] != run["run_attempt"]
                or job["name"] != check["name"] or job["conclusion"] != "success"):
            return False
    return not required


def review_gate(result, pr, ticket, review_id):
    """Bind a fresh pass to all inputs seen before the reviewer posted."""
    number = pr["number"]
    comments = discussion(f"issues/{number}/comments")
    marker = f'<!-- hex-review:{number}:{result["main"]}:{result["head"]} -->'
    current = [c for c in comments if marker in c["body"]]
    if review_id is None:
        if current:
            return dict(result, task="hold")
    else:
        expected = [marker, "<!-- hex-verdict:pass -->", "<!-- hex-findings:none -->",
                    "<!-- hex-axes:standards=pass,spec=pass -->"]
        if len(current) != 1:
            return dict(result, task="hold")
        review = current[0]
        lines = review["body"].splitlines()
        if (review["id"] != review_id or review["user"]["login"] != PROJECT.split("/")[0]
                or review["created_at"] != review["updated_at"] or lines[:4] != expected
                or any("<!-- hex-" in line for line in lines[5:])):
            return dict(result, task="hold")
        if not trusted_checks(pr):
            return dict(result, task="hold")
        comments.remove(review)
        result = dict(result, task="merge", review_files=pr["files"])
    query = """query($number:Int!) {
      repository(owner:"Sanghvimanav",name:"godot-hex-strategy-game") {
        pullRequest(number:$number) {
          reviewRequests(first:1) { totalCount }
          reviewThreads(first:100) { totalCount nodes { isResolved } }
        }
      }
    }"""
    status = gh("api", "graphql", "-f", "query="+query, "-F", f"number={number}")
    metadata = status["data"]["repository"]["pullRequest"]
    threads = metadata["reviewThreads"]
    reviews = discussion(f"pulls/{number}/reviews")
    if (metadata["reviewRequests"]["totalCount"] != 0 or len(threads["nodes"]) != threads["totalCount"]
            or any(t["isResolved"] is not True for t in threads["nodes"])
            or any(r["state"] not in ("COMMENTED", "APPROVED", "DISMISSED") for r in reviews)):
        return dict(result, task="hold")
    inputs = [metadata, reviews, result["main"], ticket, pr, result.get("approval"), comments,
              discussion(f'issues/{ticket["number"]}/comments'),
              discussion(f"pulls/{number}/comments")]
    result["review_context"] = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    if review_id is not None and lines[4:5] != [f'<!-- hex-context:{result["review_context"]} -->']:
        return dict(result, task="hold")
    return result


@verified_reads
def snapshot(task="work", *, review_id=None, dispatch=False, details=False):
    # Read authorization only from the git host's main branch.
    main = gh("api", f"repos/{PROJECT}/commits/main", "--jq", ".sha | @json")
    path = "docs/agents/factory.json"
    listing = gh("api", f"repos/{PROJECT}/contents/docs/agents?ref={main}")
    if not any(item["path"] == path for item in listing):
        return {"task": "paused", "main": main}
    config = read_json("api", f"repos/{PROJECT}/contents/{path}?ref={main}",
                       "-H", "Accept: application/vnd.github.raw+json")
    if config["active"] is not True or (dispatch and config.get("event_dispatch") is not True):
        return {"task": "paused", "main": main}
    numbers = [item["number"] for item in config["tickets"]]
    if len(numbers) != len(set(numbers)):
        raise ValueError("Duplicate milestone ticket")
    comparisons = [e for e in config["tickets"] if "comparison" in e]
    if comparisons:
        ids = [plan["record"]["experiment_id"] for entry in comparisons for plan in entry["comparison"]]
        if (len(set(ids)) != len(ids) or config.get("milestone_ticket") in numbers
                or any(e["kind"] != "experiment" for e in comparisons)):
            raise ValueError("Invalid comparison roster")
    if task in ("plan", "retro"):
        result = report(task, config, main, date.today())
        if result["task"] in ("retro", "plan"):
            result["recurring_findings"] = recent_patterns()
        return result
    if dispatch and task == "work" and "independent" in config:
        from factory_parallel import select
        selected = select(config, main, details, review_id)
        if selected is not None:
            return selected
        # Only a fully delivered group may advance to the existing retro queue.
    for entry in work_entries(config, task):
        n = entry["number"]
        if type(n) is not int or n <= 0 or not entry["scope"].strip():
            raise ValueError("Invalid ticket or missing scope")
        if entry.get("kind") not in ("engineering", "experiment"):
            return {"task": "hold", "main": main, "ticket": n}
        fields = "number,url,state,stateReason,labels,blockedBy,assignees,closedByPullRequestsReferences"
        fields += ",title,body"
        if "retro" in entry:
            fields += ",author"
        ticket = gh("issue", "view", str(n), "-R", PROJECT, "--json", fields)
        if ticket["state"] == "CLOSED" and ticket["stateReason"] == "COMPLETED":
            gate = completion_gate(entry, ticket, main)
            if gate:
                return {"task": gate, "main": main, "ticket": n}
            continue
        if "retro" in entry and not retro_allowed(ticket, entry):
            continue
        if entry["kind"] == "experiment":
            if task == "research" and "comparison" in entry:
                from factory_research import binding, eligible
                parent = config.get("milestone_ticket")
                if eligible(ticket, parent, entry):
                    return dict(task="research", main=main, ticket=n, entry=entry,
                                binding=binding(parent, entry))
                return dict(task="hold", main=main, ticket=n)
            return {"task": "await-experiment", "main": main, "ticket": n}
        return engineering(entry, ticket, main, task, dispatch, details, review_id)
    return {"task": "complete", "main": main}


def engineering(entry, ticket, main, task, dispatch, details, review_id):
    n = entry["number"]
    prs = gh("pr", "list", "-R", PROJECT, "--head", f"factory/{n}", "--state", "all",
             "--limit", "2", "--json", "number")
    result = {"main": main, "ticket": n, "scope": entry["scope"], "task": "hold"}
    if len(prs) > 1:
        return result
    pr = None
    if prs:
        pr = gh("pr", "view", str(prs[0]["number"]), "-R", PROJECT, "--json",
                "number,author,state,isCrossRepository,headRefName,headRefOid,baseRefName,"
                "baseRefOid,closingIssuesReferences,statusCheckRollup,mergeStateStatus,"
                "reviewDecision,isDraft,files,changedFiles,additions,deletions,title,body")
        result.update(pr=pr["number"], head=pr["headRefOid"])
        if dispatch and details:
            result["pr_details"] = pr
        if pr["state"] == "OPEN" and not pr["isCrossRepository"]:
            comparison = gh("api", f"repos/{PROJECT}/compare/{main}...{pr['headRefOid']}")
            if comparison["status"] != "ahead":
                return dict(result, task="refresh")
    elif any(ref["ref"] == f"refs/heads/factory/{n}" for ref in
             gh("api", f"repos/{PROJECT}/git/matching-refs/heads/factory/{n}")):
        return result
    if "retro" in entry:
        _, line, perspective, category, path = entry["retro"]
        result.update(retro_file=path, retro_category=category, perspective=perspective, approval=line)
        if pr and (pr["changedFiles"] != 1 or len(pr["files"]) != 1
                   or pr["files"][0]["path"] != path
                   or pr["files"][0]["changeType"] != RETRO_LIMITS[category][1]
                   or not 0 < pr["additions"] + pr["deletions"] <= 100):
            return result
    if dispatch and details:
        result["ticket_details"] = ticket
    result["task"] = decide(ticket, entry, pr, main)
    if dispatch and pr:
        if pr["mergeStateStatus"] == "UNKNOWN":
            return dict(result, task="waiting")
        correction = rework(result, pr)
        if correction["task"] != "waiting":
            return correction
        if (result["task"] == "check-ci" and not pr["isDraft"]
                and pr["mergeStateStatus"] != "DIRTY"
                and any(c.get("status") in ("QUEUED", "IN_PROGRESS", "PENDING")
                        for c in pr["statusCheckRollup"])):
            return dict(result, task="preview-review")
    if task == "rework" and pr:
        return rework(result, pr)
    if task == "work" and result["task"] == "independent-review-before-merge":
        return review_gate(result, pr, ticket, review_id)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", nargs="?", choices=["work", "plan", "retro", "rework"], default="work")
    parser.add_argument("--dispatch", action="store_true")
    args = parser.parse_args()
    print(json.dumps(snapshot(args.task, dispatch=args.dispatch), indent=2))
