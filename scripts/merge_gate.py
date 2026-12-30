"""Publish one fresh independent pass and verify the merge without a handoff."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

import factory
from github_reads import verified_reads


def admission(**kwargs):
    if os.environ.get("HEX_EVENT_DISPATCH") == "1":
        kwargs["dispatch"] = True
    return factory.snapshot(**kwargs)


def trusted_git(*args):
    return subprocess.check_output(
        ["/usr/bin/git", *args], cwd=Path(__file__).resolve().parents[1],
        env={"PATH": "/usr/bin:/bin", "TMPDIR": "/tmp",
             "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"},
        text=True, timeout=45)


def verify_diff(base, head, files):
    diff = trusted_git("--no-replace-objects", "diff", "--no-ext-diff", "--no-textconv",
                       "--raw", "--numstat", "--no-renames", base, head, "--")
    rows = diff.splitlines()
    expected = {f["path"]: f["changeType"] for f in files}
    count = len(expected)
    if len(rows) != 2 * count or not 1 <= count <= 3:
        raise ValueError("Unexpected diff")
    total = 0
    for raw, stat in zip(rows[:count], rows[count:]):
        info, path = raw.split("\t")
        added, deleted, name = stat.split("\t")
        before, after, _, _, change = info.split()
        allowed = {"ADDED": (":000000", "100644", "A"), "MODIFIED": (":100644", "100644", "M")}
        if name != path or (before, after, change) != allowed.get(expected.pop(path, None)):
            raise ValueError("Unapproved path, mode or change type")
        total += int(added) + int(deleted)  # Binary diffs have '-' counts and fail closed.
    if not 1 <= total <= 100:
        raise ValueError("Unexpected diff size")


def claim_review(review_id):
    if type(review_id) is not int or review_id <= 0:
        raise ValueError("Expected a positive review comment ID")
    common = trusted_git("rev-parse", "--path-format=absolute", "--git-common-dir")
    claim = Path(common.rstrip("\n")) / "hex-merge-claims" / str(review_id)
    try:
        claim.mkdir(parents=True)
    except FileExistsError as error:
        raise ValueError("Review already used. Reconcile manually.") from error


@verified_reads
def verify_merge(pr, base, head, review_id, context):
    if not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (base, head)):
        raise ValueError("Expected full base and head SHAs")
    project = factory.PROJECT
    if factory.gh("api", "user")["login"] != project.split("/")[0]:
        raise ValueError("Unexpected reviewer account")
    job = admission(review_id=review_id)
    if (job["task"] != "merge" or job["pr"] != pr or job["main"] != base
            or job["head"] != head or job["review_context"] != context):
        raise ValueError("Review is missing, blocked or stale")
    verify_diff(base, head, job["review_files"])
    latest = factory.gh("pr", "view", str(pr), "-R", project, "--json",
                        "state,baseRefName,baseRefOid,headRefOid,mergeStateStatus")
    if (latest["state"] != "OPEN" or latest["baseRefName"] != "main" or latest["baseRefOid"] != base
            or latest["headRefOid"] != head or latest["mergeStateStatus"] != "CLEAN"):
        raise ValueError("PR changed during review")
    return job["ticket"]


def merge(pr, base, head, review_id, context):
    # A rejected or interrupted attempt consumes the pass, even if inputs revert.
    claim_review(review_id)
    ticket = verify_merge(pr, base, head, review_id, context)
    project = factory.PROJECT
    subprocess.run(["gh", "pr", "merge", str(pr), "-R", project, "--squash",
                    "--match-head-commit", head], check=True, timeout=45)
    if (factory.gh("pr", "view", str(pr), "-R", project, "--json", "state")["state"] != "MERGED"
            or factory.gh("issue", "view", str(ticket), "-R", project,
                          "--json", "state")["state"] != "CLOSED"):
        raise RuntimeError("Check merge and ticket state manually. Do not retry.")


def publish_and_merge(pr, base, head, context, body):
    """No polling for a comment ID and no retries after an uncertain write."""
    header = [f"<!-- hex-review:{pr}:{base}:{head} -->", "<!-- hex-verdict:pass -->",
              "<!-- hex-findings:none -->", "<!-- hex-axes:standards=pass,spec=pass -->",
              f"<!-- hex-context:{context} -->"]
    lines = body.splitlines()
    if (lines[:5] != header or not any(line.strip() for line in lines[5:])
            or any("<!-- hex-" in line for line in lines[5:])):
        raise ValueError("Expected an exact five-line pass and review reports")
    if factory.gh("api", "user")["login"] != factory.PROJECT.split("/")[0]:
        raise ValueError("Unexpected reviewer account")
    job = admission()
    if (job["task"] != "independent-review-before-merge" or job["pr"] != pr
            or job["main"] != base or job["head"] != head or job["review_context"] != context):
        raise ValueError("Review inputs changed before publication")
    result = subprocess.run(
        ["gh", "api", f"repos/{factory.PROJECT}/issues/{pr}/comments",
         "--method", "POST", "--input", "-", "--jq", ".id"],
        input=json.dumps({"body": body}), text=True, stdout=subprocess.PIPE, check=True, timeout=45)
    review_id = json.loads(result.stdout)
    merge(pr, base, head, review_id, context)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("base")
    parser.add_argument("head")
    parser.add_argument("context")
    parser.add_argument("--pass-file", type=Path, required=True)
    args = parser.parse_args()
    publish_and_merge(args.pr, args.base, args.head, args.context, args.pass_file.read_text())
