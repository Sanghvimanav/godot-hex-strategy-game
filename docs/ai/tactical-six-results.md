# V1 tactical results · 28 December 2026

**Sentinel won seven games, lost four and reached the turn limit once
against Balanced.** Command captures accounted for all four losses.
Balanced remains the default. This public diagnostic cannot qualify a
challenger or establish faction balance.

## Six formations, both seats

At revision `a3b7a98`, the [public 3v3 suite](tactical-six.md) ran each
formation twice with the policies swapping factions on the same board.
Each cell shows Sentinel’s result, the final turn and how the game ended.
For Command captures, the unit shown belongs to the winner.

| Formation | Sentinel as Terran | Sentinel as Zerg |
| --- | --- | --- |
| Contact | Win on 7 by elimination | Win on 6 by elimination |
| Column | Loss on 12 to Shardling capture | Loss on 9 to Marine capture |
| Pincer | Loss on 10 to Zergling capture | Win on 12 by Zergling capture |
| Echelon | Win on 15 by Excavator capture | Win on 13 by elimination |
| Screen | Loss on 14 to Zergling capture | Win on 9 by Shardling capture |
| Reserve | Unresolved at turn 60 | Win on 7 by elimination |

Sentinel won both games on Contact and Echelon. Balanced won both on
Column. Zerg won both on Pincer and Screen regardless of policy. In the
unresolved Reserve game, the final 30 turns produced only two distinct
end-of-turn states. A Marine, Scout and Excavator remained against a lone
Shardling. The game ended at the cap without a draw or a winner.

## Scores and faction split

| Sentinel seat | Wins | Losses | Draws | Unresolved | Resolved score | Caps as losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Terran | 2 | 3 | 0 | 1 | 40.00% | 33.33% |
| Zerg | 5 | 1 | 0 | 0 | 83.33% | 83.33% |
| Overall | 7 | 4 | 0 | 1 | 63.64% | 58.33% |

Eleven of 12 games resolved (91.67%). Seven ended by Command capture
and four by elimination. The resolved score excludes the cap. The last
column gives it zero points.

Across both policies, Terran won three games and Zerg won eight, with
one unresolved. The [earlier economy Command run](command-results.md)
produced ten Terran wins and two Zerg wins. The unit rosters and starting
formations both changed, and the tactical boards have no resources.
These six public pairs cannot isolate the reason for the different split.
Keep the samples separate.

## Timing and verification

| Policy | Decisions | p95 | Maximum | Missed five-second deadlines |
| --- | ---: | ---: | ---: | ---: |
| Balanced | 174 | 54.852 ms | 65.019 ms | 0 |
| Sentinel | 174 | 918.583 ms | 1,349.454 ms | 0 |

The single local worker completed 12 games in 90.94 seconds, charged as
91 seconds at USD 0 incremental cost. Saved-order replay reproduced the
report for all six pairs. It checks views, legal orders, state transitions
and outcomes using the same simulator. It cannot independently verify
which planner produced the orders or how long it took.

The [Experiment record](tactical-six/records/exp-tactical-six-124ebd7ab1674ccd86b31b8d7e280c9a.json)
and [evidence manifest](tactical-six/evidence/exp-tactical-six-124ebd7ab1674ccd86b31b8d7e280c9a.json)
preserve the conditions and results. All eight digests matched the six
pair files, aggregate report and completed record during consolidation.
