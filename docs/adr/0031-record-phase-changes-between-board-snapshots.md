# Record phase changes between board snapshots

End-of-turn totals lose intermediate outcomes, while copying the board after every phase duplicates unchanged units. Keep the starting board and authoritative final board, with ordered checkpoints for the seven action phases and a separate checkpoint for end-of-turn effects. Record absolute before and after values for affected units and changes to the match, so playback can show each outcome without recalculating it.

## Consequences

Cover movement, hits, healing, self-damage, HP, energy, status effects, spawning, death, command capture and victory. Playback can skip empty phases, but seeking to a phase requires applying earlier changes from the starting board.

AI search can omit detailed recording to avoid building playback data for hypothetical turns. The same starting state and orders must produce identical gameplay outcomes with recording enabled or disabled.

## Data contract

Use a typed GDScript TurnResult for played turns, with the turn number, starting state, submitted orders, phase results, final state and match outcome. Retain the pure-state representation for simulation. Serialize explicitly to versioned dictionaries at storage and network boundaries.

Visual history lives in memory. For an older network payload, present only supported, observable facts and reconcile with the supplied authoritative state. Missing facts stay unknown. Retire the old combat pipeline and keep ReplayV1 as an independent check of the recorded orders.

Retain the most recent eight detailed player views for visual replay. Keep a compact full-match history for authorized analysis without duplicating every board snapshot in both histories.
