# Parallel AI work

1. **Scope.** Name one integrator. Record the goal, base SHA, acceptance checks and exclusions in the task thread. Keep the [research limits](../experiments/agent-operations.md) in force. A coding assignment grants no experiment or spending authority.
2. **Assign.** Give each independent slice one writer, a separate branch and worktree, owned paths and a focused check. Assign shared files explicitly. For dependent work, agree on the interface and give the consumer the producer's commit as its base.
3. **Review.** Return related fixes to the same writer with the failing case. Have an independent reviewer inspect the diff against the goal and reproduce the key check at the reported SHA. If a dependency changes, refresh the consumer and repeat affected checks.
4. **Integrate.** The integrator applies reviewed changes in dependency order, resolves overlaps with the writers and checks the combined diff against the original scope. Run the [required tests](../../AGENTS.md) on the integrated revision before a PR. Report skipped checks and unresolved findings.

## Handoff

Update this block in the task thread when work changes hands. Keep raw evidence private.

```text
Ticket / writer / branch / base SHA → head SHA
Change and result / upstream revisions / downstream consumers
Commands and outcomes / independent review / safe evidence references
Remaining risks or blockers / next action and assignee / decisions reserved for owner
```
