# Lock accepted orders and commit each turn atomically

A late submission can replace a locked choice or enter a different turn, and a failed resolution can leave a partially changed board. Bind each accepted submission to its match, match instance, turn and player, and acknowledge identical retries without executing them again. Resolve and adjudicate on isolated state, then publish the validated state and history together before presentation.

## Consequences

A rejected submission leaves the draft editable. A failed resolution preserves the previous committed state and history and keeps accepted orders locked. A terminal decision closes submissions immediately, even while clients are still watching the final phase. A restart creates a fresh instance so old messages cannot affect the new game.
