# Experiment system

This directory is the working specification for autonomous AI experimentation. It is split by operational concern so implementation can proceed independently without turning `CONTEXT.md` into a policy document.

The proposed artifact layout is `records/` holds versioned Experiment records, `evidence/` holds compact Evidence manifests, `views/` holds generated human-readable views, and `catalog.json` indexes the records. For implemented formats see the [workflow framework](../EXPERIMENT_FRAMEWORK.md) and [local controller](../ai/research-controller.md).

- [Record lifecycle](record-lifecycle.md): what qualifies as an Experiment, its records, completion, and Backfill.
- [Agent operations](agent-operations.md): the Experiment agent’s authority and completion triggers.
- [Checkpoint lineage](checkpoint-lineage.md): fresh starts, resumable models, retention, and archival.
- [Promotion reviews](promotion-reviews.md): human-owned promotion decisions and candidate reviews.
- [Concurrent execution](concurrent-execution.md): branches, worktrees, exact revisions, and rebases.

`CONTEXT.md` remains the shared glossary. `docs/adr/` is the immutable decision history.
