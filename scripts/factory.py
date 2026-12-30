"""Read-only admission for the Mac's Codex tasks. Never executes PR code."""
import argparse
from datetime import date
import json
import re
import subprocess

PROJECT = "Sanghvimanav/godot-hex-strategy-game"
REQUIRED = {"Headless test suite", "Python value-model tests"}


def gh(*args):
    return json.loads(subprocess.check_output(["gh", *args], text=True, timeout=45))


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
            small_change(pr, entry.get("auto_merge_files", []))):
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
                      "state,stateReason,number")
            if (item["number"] != number or item["state"] != "CLOSED" or
                    item["stateReason"] != "COMPLETED"):
                return {"task": "waiting", "main": main}
            gate = checkpoint_gate(entry)
            if gate:
                break
    pages = gh("api", "--paginate", "--slurp",
               f"repos/{PROJECT}/issues/{parent}/comments?per_page=100")
    comments = [c for page in pages for c in page
                if c["user"]["login"] == PROJECT.split("/")[0]]
    if gate in ("creator-test", "evidence-gap"):
        marker = f"<!-- hex-{gate}:{parent}:{number} -->"
        if any(c["body"].startswith(marker) for c in comments):
            return {"task": "waiting", "main": main}
        return dict(task=gate, main=main, ticket=parent, source=number, marker=marker)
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


def snapshot(task="work"):
    # Read authorization only from the git host's main branch.
    main = gh("api", f"repos/{PROJECT}/commits/main", "--jq", ".sha | @json")
    path = "docs/agents/factory.json"
    listing = gh("api", f"repos/{PROJECT}/contents/docs/agents?ref={main}")
    if not any(item["path"] == path for item in listing):
        return {"task": "paused", "main": main}
    config = json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{PROJECT}/contents/{path}?ref={main}",
         "-H", "Accept: application/vnd.github.raw+json"], timeout=45))
    if config["active"] is not True:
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
        return report(task, config, main, date.today())
    for entry in config["tickets"]:
        n = entry["number"]
        if type(n) is not int or n <= 0 or not entry["scope"].strip():
            raise ValueError("Invalid ticket or missing scope")
        if entry.get("kind") not in ("engineering", "experiment"):
            return {"task": "hold", "main": main, "ticket": n}
        ticket = gh("issue", "view", str(n), "-R", PROJECT, "--json",
                    "number,url,state,stateReason,labels,blockedBy,assignees,closedByPullRequestsReferences")
        if ticket["state"] == "CLOSED" and ticket["stateReason"] == "COMPLETED":
            gate = checkpoint_gate(entry)
            if gate:
                return {"task": gate, "main": main, "ticket": n}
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
                    "reviewDecision,isDraft,files,changedFiles,additions,deletions")
            result.update(pr=pr["number"], head=pr["headRefOid"])
            if pr["state"] == "OPEN" and not pr["isCrossRepository"]:
                comparison = gh("api", f"repos/{PROJECT}/compare/{main}...{pr['headRefOid']}")
                if comparison["status"] != "ahead":
                    return dict(result, task="refresh")
        elif any(ref["ref"] == f"refs/heads/factory/{n}" for ref in
                 gh("api", f"repos/{PROJECT}/git/matching-refs/heads/factory/{n}")):
            return result
        result["task"] = decide(ticket, entry, pr, main)
        return result
    return {"task": "complete", "main": main}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", nargs="?", choices=["work", "plan", "retro"], default="work")
    print(json.dumps(snapshot(parser.parse_args().task), indent=2))
