"""Read-only admission for the Mac's two Codex tasks. Never executes PR code."""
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


def snapshot():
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
    for entry in config["tickets"]:
        n = entry["number"]
        if type(n) is not int or n <= 0 or not entry["scope"].strip():
            raise ValueError("Invalid ticket or missing scope")
        ticket = gh("issue", "view", str(n), "-R", PROJECT, "--json",
                    "number,url,state,stateReason,labels,blockedBy,assignees,closedByPullRequestsReferences")
        if ticket["state"] == "CLOSED" and ticket["stateReason"] == "COMPLETED":
            continue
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
    print(json.dumps(snapshot(), indent=2))
