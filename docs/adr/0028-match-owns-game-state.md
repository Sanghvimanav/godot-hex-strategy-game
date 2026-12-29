# Let the match own game state between turns

Rebuilding state from animated units gave the board and Arena separate versions of the same turn. The local match or multiplayer server owns the authoritative state across turns, while the board presents a player view and collects orders. The match resolves the exact committed orders from its planning state, then applies the configured match rules once before releasing the completed result.

## Responsibilities

TurnExecutionCore resolves unit interactions. Match rules adjudicate elimination, command capture, victory and turn limits. Arena supplies its configuration and keeps the submitted orders, AI diagnostics and result in history, including for preview play.

Single-player and multiplayer use the same TurnPlayback component. Queue presentation events such as victory until playback finishes or is skipped, without delaying the authoritative decision. Retire TurnExecutor and unused execution paths once callers and tests have migrated.

Initialize visual and headless matches from the same scenario definitions and configuration. Assign stable unit IDs before rendering the board so a scene rebuild cannot change a unit’s identity.
