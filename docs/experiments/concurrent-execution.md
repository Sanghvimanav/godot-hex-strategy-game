# Concurrent experiment execution

Each Experiment agent uses its own worktree and isolated branch for Challenger or training-code changes. A measured GitHub Actions run checks out the exact immutable commit SHA named by its planned record. Main, later merges, and other agent workspaces cannot alter an in-flight run.

The agent may test code before review. When results make a change worth retaining or considering for promotion, it opens a review request. After ordinary checks pass, the agent may merge it to main.

If main advances and a branch no longer merges cleanly, the agent may rebase. The rebased SHA is a new linked confirmation Experiment; it does not replace the original result or silently inherit its evidence.
