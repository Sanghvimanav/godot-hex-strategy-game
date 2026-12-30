# Share playback between live play and replay

Separate animation paths let replay delay HP changes until the end of a turn and let stale callbacks hide restored survivors. Use one playback engine for both modes, with a different destination on completion, skip or recovery. Live play reconciles with the authoritative final state, while replay restores the board and planning state the player left.

## Phase presentation

Animate independent actions concurrently. Let all actors finish, apply the combined outcome once, show damage, healing and deaths, then refresh visibility before advancing. Show separate per-unit damage and healing totals for the phase alongside the resulting HP. Reveal the summary phase by phase, highlight the current phase and keep the completed summary available for inspection.

## Controls and recovery

Deliver normal playback and skipping first. Support speed adjustment in both modes later, with pause, previous and next phase, and restart for replay.

If animation fails or the board diverges, log the discrepancy and recover from the nearest safe recorded checkpoint. Prevent delayed callbacks from modifying restored state. Continue when possible without resolving combat again.
