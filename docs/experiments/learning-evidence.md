# Learning evidence for milestone planning

Retrospective index of selected V2 results through [PR #291](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/291).
Use the linked measured reports for provenance. This summary confers no
activation, parent selection or approval. The Phase 2 reports are on a PR stack.

## What did we learn before Phase 2?

- [E01](../ai/phase1-e01.md) established memorization. [E02](../ai/phase1-e02.md)
  retained SGD at 200 updates. [E03](../ai/phase1-e03.md) improved average
  rotated loss while sacrificing original-frame accuracy.
- [E04-A](../ai/phase1-e04a.md) exposed concentration in a single long game.
  [E04-B](../ai/phase1-e04b.md) found different winners by hits and loss.
  Leave the 20,000-decision refit excluded. [E04-C](../ai/phase1-e04c.md)
  scored 56.25% over 40 fresh games, with a paired 95% interval of 45–67.5%.
  Retain the 200-update control.
- [E05](../ai/phase1-e05.md) recovered a winning Scout interception in a puzzle
  without changing the two repeated games. Tactical success alone is insufficient.

## Phase 2 · did value and reply changes improve play?

The [first comparison](https://github.com/Sanghvimanav/godot-hex-strategy-game/blob/6088fc7/docs/ai/phase2-results.md)
scored 54.2% with a 29.2–79.2% interval. Keep it separate from the later series.

[A–D report](https://github.com/Sanghvimanav/godot-hex-strategy-game/blob/6088fc7/docs/ai/c0-abcd-results.md)
and [E–G report](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/291)
compare each arm against the same 200-update control, never head to head.
Each used 12 games on six development openings with faction swaps and five
seconds per turn. The reference opponents used Sentinel Expert settings.
These openings became familiar through reuse. Match score counts draws as half.

| Arm | Change | Score | Terran / Zerg |
|---|---|---:|---:|
| A | 1,000 updates | 50.0% | 33.3 / 66.7% |
| B | Logistic value | 66.7% | 33.3 / 100% |
| C | Projected neural value | 45.8% | 50 / 41.7% |
| D | C plus neural replies | 45.8% | 25 / 66.7% |
| E | Full encoder, unit pooling | 37.5% | 25 / 50% |
| F | E plus shared reply ranking | 37.5% | 50 / 25% |
| G | E plus learned map pooling | 45.8% | 33.3 / 58.3% |

B's gain over A vanished without one opening. F changed six results but traded
faction gains against losses. G gained one game point over E, with a paired
95% interval from −33.3 to +41.7 percentage points. On opening 1 G eliminated
two threats and captured Command. On opening 5 it allowed a simultaneous
capture. No arm tested an enemy Command occupation before turn seven.

All 48 scored A–D games and 36 E–G games replayed successfully. Two invalid
C/D attempts and the rejected initial E plan are excluded from scores.
A–D consumed 1,249 charged seconds and E–G 873, including invalid attempts
as described in the reports, with zero incremental spend. E/F ran at
1363e2bf44fbb2178197711f9d16a88998d278db and G at
6088fc77d514d4c45e3286b7b9dfb0d6d97cede5.

**Planning decision:** no fresh winner or creator-test trigger from these
comparisons. Preserve B as a reference and G as a candidate. Investigate
early recoverable threats and unfamiliar paired starts before drawing a
strength conclusion. Keep qualification against Sentinel separate.
