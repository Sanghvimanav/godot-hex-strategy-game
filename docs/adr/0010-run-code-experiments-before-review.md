# Run Challenger-code experiments on isolated branches before review

> Historical decision. The [current approval rules](../ai/implementation-plan.md#v14a--autonomous-ai-research) supersede the merge permission below. Playable-opponent merges require owner approval.

The Experiment agent commits evidence-driven Challenger and training-code changes to isolated experiment branches and may run their planned Experiments before review. Each agent uses its own worktree, and the measured run receives that workspace’s immutable commit SHA; a later merge or another agent’s work cannot change an in-flight Experiment. Main remains untouched until the agent merges a review after ordinary checks pass. The agent opens a review request only for a change whose evidence makes it worth retaining or considering for promotion. This avoids review overhead for every tentative research hypothesis while preserving exact code provenance and keeping unreviewed code out of the default branch.
