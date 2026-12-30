# Hex strategy software factory

The goal is better play on unfamiliar starts. Shipping a PR is evidence of
implementation only. Neither prediction scores nor passing CI establish
self-improvement or qualification against Sentinel.

## Services and activation

GitHub Issues is the ticket tracker. The ticket source is the owner's existing
roadmap tickets. Reuse the ticket number and search for duplicates before adding
one. Neither task files tickets. GitHub is the git host. Codex Desktop is the
orchestrator on this Mac. Each runner uses a fresh disposable worktree for
implementation or read-only Git objects for review. Codex run history and
GitHub checks suffice without a separate observability platform.

Both daily triggers start paused. Keep the local factory checkout fixed and
owner controlled. Only the owner can change its instructions. To activate,
the owner approves a PR to main containing docs/agents/factory.json with
active true and ordered tickets, then enables the two Codex tasks. Each ticket
has a positive integer number, a scope string with acceptance checks and
exclusions, and optionally auto_merge_files listing exact paths. For example,
this inactive example grants nothing.

```json
{"active":false,"tickets":[{"number":12345,"scope":"Correct the example command and verify its flags. No behavior changes.","auto_merge_files":["docs/ai/checks.md"]}]}
```

Start with one ticket. No label, comment, roadmap goal or earlier approval
activates either task. For an immediate stop pause both tasks and cancel any
active runs. Remove authorization on main before resuming. Research and its
controller remain separate and require separate authority. Do not use the
20,000-decision dataset. The Phase 2 stack and Phase 3 are outside this pilot.

## Shared protocol

Run `python3 scripts/factory.py` in the trusted factory checkout. It only
reads GitHub. Take the first incomplete approved ticket. Never skip a hold.
Verify the ticket still matches scope, every textual dependency is complete,
and no other branch, linked PR or maintainer discussion conflicts. Check that
the project remains public and the existing checks use free standard runners.
Stop on uncertain cost or access. No paid fallback.

Use atomic mkdir of hex-factory.lock under the absolute shared Git directory
(git rev-parse --path-format=absolute --git-common-dir). Only its creator
may proceed. Hold through the run, remove only the empty directory on exit.
If busy, end. A stale lock requires owner inspection. Compare fresh admission
with the original before each mutation. A changed state ends the run.
After creating the branch admission will hold. Before opening the PR verify
the only change was that exact remote branch at the tested SHA, main and
authorization are unchanged, ticket is still eligible and no PR exists.
Never overwrite or resume a partial publication automatically.

## Build task at 09:00 local

The daily trigger admits one implement result. Use scripts/ai doctor and
scripts/ai test plus focused checks per AGENTS.md. Inspect errors and skips.
Allow two local attempts in this run only. On persistent failure replace
ready-for-agent with ready-for-human and record a concise safe blocker on the
ticket. No automatic rework. If unable to write, report locally and stop.
Publish one non-draft PR from factory/N, recording tested SHA, checks and base.
The PR triggers normal GitHub checks. The next review trigger sees the PR.
Remove only the temporary worktree created by this run. Never touch the
owner's checkout. Hold, refresh or blocked means report the specific blocker
once and end. The owner resolves it before later runs can advance.

## Review task at 11:00 local

On the daily trigger read all PR comments and reviews with pagination. Skip
a previously reviewed base/head pair. Pending CI ends quietly. Failed CI,
conflicting reviews, outstanding requests or stale base go to the owner.
Verify main is an ancestor of head. Inspect the exact diff, surrounding code,
ticket, decisions and CI provenance. Verify successful Godot Tests and Value
Model Tests from trusted GitHub Actions on this revision and all applicable
checks. Never execute branch code. Require credible local test evidence.

Post at most one independent review comment per pair with the marker
`<!-- hex-review:PR:BASE_SHA:HEAD_SHA -->` using full actual values, verdict,
checks, risks and precise findings. Recheck duplicates and admission before
posting. A finding or owner-only result ends here. The owner can push a new
revision for another review. No automatic retries or PR approval.

Only a fresh independent pass in this run with independent-review-before-merge
may merge. The path and size filter is necessary but insufficient. Allow only
non-policy prose corrections or new deterministic, isolated regression tests.
Reject changes to instructions, decisions, evidence, thresholds, evaluation,
fixtures, dependencies, CI, runtime, permissions, file modes, symlinks or
binary data. Reject tests with side effects, external access, private data,
weakened assertions or expensive workloads. Escalate any doubt.

After posting, recheck admission, comments, unresolved threads, passing CI,
base, head and scope. Require no new input except this run's own comment.
Use gh pr merge with --squash and --match-head-commit HEAD_SHA, never admin,
auto-merge or a deferred merge. Verify merged state and ticket closure.
If anything fails after posting, leave to owner. A completed ticket admits
the next approved ticket on the next build trigger. At the end, report the
milestone outcome and outstanding decisions once. No run waits for a person.
