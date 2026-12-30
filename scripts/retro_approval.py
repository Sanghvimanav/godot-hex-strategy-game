"""Print one approval line for a new low-risk proposal. No GitHub writes."""
import argparse
import subprocess

from factory import PROJECT, RETRO_LIMITS, approval_line, gh, snapshot


def prepare(task, number, perspective, category, path):
    job = snapshot(task)
    if job["task"] != task or job["training_frozen"] or number in job["tickets"]:
        raise ValueError("No eligible retro")
    ticket = gh("issue", "view", str(number), "-R", PROJECT, "--json",
                "number,state,author,title,body,labels,assignees,blockedBy,closedByPullRequestsReferences")
    if (ticket["number"] != number or ticket["state"] != "OPEN" or ticket["assignees"]
            or ticket["closedByPullRequestsReferences"] or ticket["blockedBy"]["totalCount"]
            or {label["name"] for label in ticket["labels"]} != {"ready-for-agent"}):
        raise ValueError("Expected a new unassigned, unblocked retro ticket")
    line = approval_line(job["marker"], ticket, perspective, category, path)
    existing = subprocess.check_output(
        ["/usr/bin/git", "ls-tree", job["main"], "--", path], text=True, timeout=15)
    if RETRO_LIMITS[category][1] == "MODIFIED":
        if not existing.startswith("100644 blob "):
            raise ValueError("Expected an existing documentation file")
    elif existing:
        raise ValueError("Expected a new file")
    return line


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("retro", "plan"))
    parser.add_argument("number", type=int)
    parser.add_argument("perspective", choices=("factory", "development", "experiment"))
    parser.add_argument("category", choices=RETRO_LIMITS)
    parser.add_argument("path")
    print(prepare(**vars(parser.parse_args())))
