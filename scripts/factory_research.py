"""One explicitly approved local development comparison per GitHub ticket."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

import factory

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = Path(f"/private/tmp/strategy-game-shared-research-{os.getuid()}")
GODOT = "/Applications/Godot.app/Contents/MacOS/Godot"
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
from research_controller import Controller
from research_execution import digest, encode, match, private_root
import weakness_report
import research_iteration


def queue_reason(entry):
    return f"Approved factory ticket {entry['number']} entry {digest(encode(entry))}"


def verify_arm(state, exp, plan, entry):
    item = state["experiments"][exp]
    reasons = [e["reason"] for e in state["events"]
               if e["action"] == "queue" and e["experiment_id"] == exp]
    if (item["plan"] != plan or item["attempt_id"] != exp + ":1"
            or reasons != [queue_reason(entry)]):
        raise ValueError("Experiment does not match the approved ticket and plan")
    return item


def plans(controller, entry):
    control, trial = entry["comparison"]
    for plan in (control, trial):
        controller.dry_run(plan)
        match(plan)
    ids = [p["record"]["experiment_id"] for p in (control, trial)]
    if ids[0] == ids[1] or trial["iteration"]["control"] != ids[0] or "iteration" in control:
        raise ValueError("Expected a matched pair")
    # Perform the controller's cross-arm freeze check on a read-only snapshot.
    state = controller.status()
    for exp, plan in zip(ids, (control, trial)):
        if exp in state["experiments"]:
            verify_arm(state, exp, plan, entry)
    if ids[1] not in state["experiments"]:
        state["experiments"].setdefault(ids[0], dict(plan=control, evidence=[]))
        research_iteration.freeze(state, trial)
    return dict(zip(ids, (control, trial)))


def binding(parent, entry):
    return digest(encode(dict(project=factory.PROJECT, milestone=parent, entry=entry)))


def ticket_digest(issue, number):
    if (type(issue.get("number")) is not int or issue["number"] != number
            or not isinstance(issue.get("title"), str) or not isinstance(issue.get("body"), str)):
        raise ValueError("Expected the requested ticket number, title and body")
    return digest(encode(dict(project=factory.PROJECT, number=issue["number"],
                              title=issue["title"], body=issue["body"])))


def matches_ticket(issue, entry):
    try:
        return entry.get("ticket_sha256") == ticket_digest(issue, entry["number"])
    except ValueError:
        return False


def draft(data):
    """Validate a planner proposal without GitHub writes or controller changes."""
    parent, entry = data["milestone_ticket"], data["entry"]
    if (type(parent) is not int or parent <= 0 or type(entry["number"]) is not int
            or entry["number"] <= 0 or entry["number"] == parent
            or entry["kind"] != "experiment" or not entry["scope"].strip()):
        raise ValueError("Expected a milestone and distinct experiment ticket")
    controller = Controller(PRIVATE)
    pair = plans(controller, entry)
    if any(exp in controller.status()["experiments"] for exp in pair):
        raise ValueError("Draft requires unused experiment IDs")
    issue = factory.gh("issue", "view", str(entry["number"]), "-R", factory.PROJECT,
                       "--json", "number,title,body")
    entry = dict(entry, ticket_sha256=ticket_digest(issue, entry["number"]))
    return dict(task="draft", ticket=entry["number"], entry=entry, binding=binding(parent, entry),
                arms=[controller.dry_run(p) for p in pair.values()])


def eligible(ticket, parent, entry):
    labels = {row["name"] for row in ticket["labels"]}
    deps = ticket["blockedBy"]
    return (ticket["state"] == "OPEN" and matches_ticket(ticket, entry)
            and type(parent) is int and parent > 0 and parent != ticket["number"]
            and "ready-for-agent" in labels and "ready-for-human" not in labels
            and not ticket["assignees"] and not ticket["closedByPullRequestsReferences"]
            and len(deps["nodes"]) == deps["totalCount"]
            and all(d["state"] == "CLOSED" for d in deps["nodes"])
            and factory.gh("issue", "view", str(parent), "-R", factory.PROJECT,
                           "--json", "state")["state"] == "OPEN")


def authorize(controller, job, seconds=0):
    private_root(controller)
    state = controller.read_snapshot()
    permit = controller.root / "factory-approval.json"
    if (state["mode"] != "running" or state.get("simulation") or not permit.is_file()
            or permit.is_symlink() or permit.stat().st_mode & 0o077):
        raise ValueError("Research inactive")
    scope = json.loads(permit.read_text())
    remaining = (datetime.fromisoformat(scope["expires_at"]) - datetime.now(timezone.utc)).total_seconds()
    if (scope["scope"] != "factory-development" or remaining <= seconds
            or scope["bindings"].get(str(job["ticket"])) != job["binding"]):
        raise ValueError("No matching unexpired private approval")
    return state


def check_current(controller, job, seconds=0):
    if factory.snapshot("research") != job:
        raise ValueError("Admission changed")
    return authorize(controller, job, seconds)


def run_pair(controller, job, pair):
    # Freeze both arms before playing. Never retry even one reserved attempt.
    for exp, plan in pair.items():
        check_current(controller, job)
        queued = controller.queue(plan, queue_reason(job["entry"]))
        verify_arm(queued, exp, plan, job["entry"])
    for exp, plan in pair.items():
        state = check_current(controller, job)
        item = verify_arm(state, exp, plan, job["entry"])
        if controller.report(exp)["record"]["status"] == "planned":
            if item["evidence"] or any(e.get("attempt") == exp + ":1" for e in state["events"]):
                raise ValueError("Reconcile prior attempt")
            check_current(controller, job, plan["budget"]["compute_seconds"])
            controller.execute(exp, godot=GODOT)
        if controller.report(exp)["record"]["status"] != "completed":
            raise ValueError("Incomplete attempt. Operator reconciliation required")


def evidence(controller, pair, entry):
    state = controller.read_snapshot()
    for exp, plan in pair.items():
        item = verify_arm(state, exp, plan, entry)
        run = controller.report(exp)
        if run["record"]["status"] != "completed" or "arena:" + run["sha256"] not in item["evidence"]:
            raise ValueError("Missing completed Arena evidence")
    trial = list(pair)[1]
    decisions = [e["decision"] for e in state["events"]
                 if e["action"] == "iteration" and e["experiment_id"] == trial]
    report = weakness_report.report([tuple(pair)], controller, [])
    return report, decisions[0] if decisions else None


def result_body(controller, entry, pair, report, decision):
    events = controller.read_snapshot()["events"]
    totals = [e for e in events if e["action"] == "finish"
              and e["attempt"] in {exp + ":1" for exp in pair}]
    if len(totals) != 2 or any(t["failed"] for t in totals):
        raise ValueError("Incomplete settlement")
    if decision["overall"] != report["overall"] or decision["evidence"] != [
            exp + ":1:" + controller.report(exp)["sha256"] for exp in pair]:
        raise ValueError("Inconsistent decision")
    trial = entry["comparison"][1]
    frozen = trial["record"]["frozen_conditions"]
    # Never serialize the private decision, findings, game IDs or replay notes.
    lines = [f'<!-- hex-result:{entry["number"]}:{digest(encode(entry))} -->',
             '## Development comparison',
             trial["record"]["hypothesis"], trial["success"], trial["failure"],
             f'Control and trial: {" / ".join(pair)}. Revision {frozen["code_revision"]}.',
             f'Fixed opponent {trial["opponents"][0]}, {frozen["execution"]["decision_time_budget_ms"]} ms per decision.',
             f'{sum(t["games"] for t in totals)} games, {sum(t["seconds"] for t in totals)} charged seconds, USD 0.',
             '| Group | Wins / draws / losses / caps | Resolved score | Caps as losses |',
             '|---|---|---|---|']
    for group in ("overall", "terran", "zerg"):
        scores = report["overall"] if group == "overall" else report["faction"][group]
        for arm in ("control", "trial"):
            row = scores[arm]
            counts = " / ".join(str(row[k]) for k in ("wins", "draws", "losses", "unresolved"))
            lines.append(f'| {group} {arm} | {counts} | {row["score"]} | {row["caps_as_losses"]} |')
    error = decision["uncertainty"]
    lines += ["", f'Paired difference {decision["overall"]["delta_pp"]} pp. '
              f'Opening SE {error["se_pp"]} pp across {error["openings"]} openings.',
              f'New losses reviewed: {len(decision["new_losses"])}. Blocks: {", ".join(decision["blocks"]) or "none"}.',
              f'Diagnostic verdict: {decision["outcome"]}. Next: {decision["next_action"]}.',
              "Familiar openings only. No qualification, promotion or change to defaults.",
              "Evidence references: " + ", ".join(decision["evidence"])]
    return "\n".join(lines)


def comments(number):
    return [c["body"] for c in factory.owner_comments(number)]


def delivered(entry):
    """Recheck the controller and exact public receipt before advancing."""
    controller = Controller(PRIVATE)
    pair = plans(controller, entry)
    report, decision = evidence(controller, pair, entry)
    return bool(decision and result_body(controller, entry, pair, report, decision)
                in comments(entry["number"]))


def deliver(controller, job, body):
    n = job["ticket"]
    args = [str(n), "-R", factory.PROJECT]
    seen = comments(n)
    if body not in seen:
        if any(c.startswith(f"<!-- hex-result:{n}:") for c in seen):
            raise ValueError("Conflicting receipt")
        check_current(controller, job)
        subprocess.run(["gh", "issue", "comment", *args, "--body-file", "-"],
                       input=body, text=True, check=True, timeout=45, stdout=subprocess.DEVNULL)
    if body not in comments(n):
        raise ValueError("Delivery unverified")
    check_current(controller, job)
    subprocess.run(["gh", "issue", "close", *args, "--reason", "completed"],
                   check=True, timeout=45)
    closed = factory.gh("issue", "view", *args, "--json", "state,stateReason,number,title,body")
    if (closed["state"] != "CLOSED" or closed["stateReason"] != "COMPLETED"
            or not matches_ticket(closed, job["entry"])):
        raise ValueError("Closure unverified")


def cycle(action, review=None):
    job = factory.snapshot("research")
    if job["task"] != "research":
        return {"task": job["task"]}
    controller = Controller(PRIVATE)
    pair = plans(controller, job["entry"])
    if action == "preview":
        return dict(task="preview", ticket=job["ticket"], binding=job["binding"],
                    arms=[controller.dry_run(p) for p in pair.values()])
    if factory.gh("api", "user")["login"] != factory.PROJECT.split("/")[0]:
        raise ValueError("Unexpected publishing identity")
    check_current(controller, job)
    if action == "run":
        run_pair(controller, job, pair)
    report, decision = evidence(controller, pair, job["entry"])
    if decision is None:
        trial = list(pair)[1]
        if action == "run":
            return dict(task="review", ticket=job["ticket"], trial=trial,
                        new_losses=report["new_losses"], measures=report["measures"],
                        faction=report["faction"], family=report["family"], blocks=report["blocks"])
        if (set(review) != {"trial", "findings", "replays", "tradeoffs", "regression_review"}
                or review["trial"] != trial):
            raise ValueError("Expected review of current trial")
        check_current(controller, job)
        decision = controller.iterate(review)
    body = result_body(controller, job["entry"], pair, report, decision)
    deliver(controller, job, body)
    return dict(task="delivered", ticket=job["ticket"], outcome=decision["outcome"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("draft", "preview", "run", "finish"), default="preview", nargs="?")
    action = parser.parse_args().action
    if action == "draft":
        print(json.dumps(draft(json.load(sys.stdin))))
    else:
        print(json.dumps(cycle(action, json.load(sys.stdin) if action == "finish" else None)))
