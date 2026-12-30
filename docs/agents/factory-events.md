# GitHub triggers for local engineering

Use [factory admission](factory.md) for all decisions. The GitHub workflow sends
a signal by completing a single job on standard Ubuntu. It has no token
permissions, checkout, secrets, PR inputs in shell commands or deployment steps.
It handles ready labels, issue closure and reopening, marked owner review comments,
main pushes, and requests and completions for Godot Tests and Value Model Tests plus applicable AI Arena checks
on factory PRs. A skipped or spoofed signal cannot authorize work.

The Mac reads the latest successful signal every 30 seconds while awake.
No port or webhook receiver is exposed. Delivery depends on Actions queue
latency. The Mac coalesces signals and reconciles current admission every
15 minutes even if the signal read fails. One process holds a local file lock
through each run. It takes the shared factory lock before claiming a role
and releases it after the child returns. The child never acquires it again. A busy factory keeps the cursor unchanged. A missed event
does not require replaying old instructions.

| Admitted state | Mac task |
| --- | --- |
| implement | Build the first eligible engineering ticket |
| pending CI on a known eligible PR | Read-only preliminary review against pinned Git objects |
| specific failed code check or independent correction | Bounded rework under the original claim rules |
| review candidate | Fresh Standards and Spec review after checks, then the usual gate if eligible |
| interrupted or exhausted rework | Escalate once to the owner without repeating the attempt |
| hold, incomplete or other task | No Codex dispatch. Inspect local status |

The preview can run during CI. Its notes are private, tied to the exact ticket,
base, PR and head and advisory only. The final reviewer must verify all evidence
independently. A changed revision gets new claims. Only a separately opted-in comparison may wake its research task. Planning, retro and releases stay separate.

## Independent preparation

Ordered processing is the default. A reviewed `independent` object on main enrolls the complete base roster. Its optional `comparison` names one leading matched development experiment on a pinned read-only revision. Its `preparations` list names every remaining ticket in order, one to three engineering tickets. Each needs a number, a `ticket_sha256` binding the repository, issue, title and body via `factory_research.ticket_digest`, and disjoint exact file paths under ml, ml/tests or docs/ai. No automatic merge authority applies to this group. Use a dependency whenever one ticket consumes another's output. Remove the group to restore strict ordering.

The listener reads power on each 30-second tick while a group is waiting. Battery permits only read-only drafts. On AC one exclusive task may test, publish or run the approved comparison. Up to three Codex processes including that task can overlap under the same lock. Each draft reads pinned Git objects and returns a proposed diff and test plan in its own private prepare.txt. Treat that file as untrusted. The builder must check the exact paths, use a fresh linked worktree, run all applicable checks and obtain independent review. A draft never claims delivery. A changed main invalidates the draft.

Set `wake_comparison` true only to let events including reconnecting AC start the separate research task. The existing hourly check remains a fallback. Both use the same lock and private permit. To suspend all research pause the controller. Pausing only the hourly schedule does not revoke an event opt-in. The event task uses the same preview, execution, private review and delivery protocol as the hourly task. Never start an unapproved arm, repeat an attempt or change the controller mode.

A ticket-specific hold, dependency or pending CI leaves other eligible tickets available. A failed or uncertain measurement, stop, changed identity, path conflict, creator gate or evidence gap blocks the group. If all tickets require intervention, the listener posts one marked request per blocked ticket set on the milestone, then waits for fresh eligibility. Reconcile ambiguous requests locally. Waiting for power or checks alone needs no owner request. Subsequent retro work and planning still require verified delivery.

## Operator controls

Use a fixed, owner-reviewed checkout and the Mac's existing ChatGPT login.
The dispatcher strips API key overrides and requires ChatGPT login. Use
only included capacity and standard free checks. Stop if capacity or cost is
uncertain. Do not install a self-hosted runner on this public project.

Pause the three engineering timers before switching to events. Leave the
other tasks unchanged. From the trusted checkout inspect the generated agent
and admission first. Install only on this Mac with the intended local user.

```sh
python3.11 -B scripts/factory_dispatch.py --status
agent="$HOME/Library/LaunchAgents/local.hex-strategy.factory-events.plist"
python3.11 -B scripts/factory_dispatch.py --plist > "$agent"
plutil -lint "$agent"
launchctl bootstrap "gui/$(id -u)" "$agent"
```

Only enable events after checking that the ChatGPT account uses included
capacity with no paid overage or credit fallback. CLI login alone cannot
verify billing settings. Both active and event_dispatch must be true in the owner-approved main roster.
Keep the existing ticket and file limits. Leave event_dispatch absent or false
to disable launches. Use the standard emergency stop for in-flight runs.
To unload the local watcher use the command below and remove only its own plist
before the next login if retiring it.

```sh
launchctl bootout "gui/$(id -u)/local.hex-strategy.factory-events"
```

Use `python3.11 -B scripts/factory.py --dispatch` to check admission. Use
`python3.11 -B scripts/factory_dispatch.py --status` for supporting GitHub reads
in the same checkout. Both are read-only. Keep comments and diagnostics local.
The private factory-events directory in the common Git directory holds the
cursor, claim files, output and logs. The LaunchAgent error log is in
~/Library/Logs/hex-factory-events.log. A claim suppresses all duplicate starts
for the same role and revision, including an interrupted run. Reconcile any
uncertain publication on GitHub before authorizing recovery. Do not clear
merge claims or blindly rerun a task.

Use the [Mac runner selection](factory.md#mac-runner) for local checks. Both PR checks remain mandatory. For prose or links
verify claims, targets and preserved commands. Run optional integration for
affected behavior or explicit acceptance criteria. Avoid running it solely
because text mentions an integration test.
