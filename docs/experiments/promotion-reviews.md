# Promotion reviews

Use the [full-game Promotion gate](../../AI_ROADMAP.md#promotion-gates) for new reviews. The [historical Micro Arena thresholds](../adr/0020-full-game-promotion-evidence.md) alone cannot establish eligibility, even if an older collector reports a pass. A human alone decides whether a Challenger becomes the default opponent.

When the agent finds promotion-eligible evidence, it opens a dedicated repository review for the exact Challenger checkpoint. The review contains the completed Experiment record and Evidence manifest. It is a prompt for human judgment, never authorization for automatic promotion.

An unanswered promotion review remains pending without reminders or automatic escalation. The agent may continue work on the Challenger while it is pending. A revised checkpoint opens a new review instead of modifying an earlier one, so an earlier candidate remains available if later work regresses.
