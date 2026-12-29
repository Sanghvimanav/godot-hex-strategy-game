# Sentinel full-game confirmation · #127

**The strength comparison is inconclusive. The official gate is blocked.**
All 12 games reached the turn limit, so there is no resolved result from
which to estimate strength. Balanced remains the default champion.

The later [Command follow-up](command-results.md) resolved all 12 games
on fresh openings. Its results are separate from this elimination-only run.

## What ran

One approved [supervised attempt](sealed-confirmation.md) at public code
revision `e23046d` used `full-game-v2` and the
[`economy_transfer_v1` rules](economy-transfer.md). The evaluator mirrored
six openings, swapping factions on each. The run stopped at the planned
sample cap of 12 games. Settlement recorded 1,902 seconds and USD 0
incremental cost. The attempt is consumed. No extension, retry or tuning
followed.

| Sentinel seat | Games | Wins | Draws | Losses | Capped at turn 60 | Resolution |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Terran | 6 | 0 | 0 | 0 | 6 | 0% |
| Zerg | 6 | 0 | 0 | 0 | 6 | 0% |
| Overall | 12 | 0 | 0 | 0 | 12 | 0% |

The [gate](full-game-gate.md) requires at least 80% resolution, or 10
games in this sample. With zero resolved games, the resolved score and
whole-opening 95% interval are undefined. Counting every cap as a loss
gives **0% for each policy** and 0% in each faction. That sensitivity
measure awards no points for unfinished games. It cannot demonstrate
equivalence or a faction advantage. These elimination games had no
Command objectives, so they cannot settle the Command risks in the
[compact screen](sentinel-screen.md).

## Decision cost and audit

| Policy | Decisions | p95 elapsed | Missed five-second deadlines |
| --- | ---: | ---: | ---: |
| Balanced | 720 | 969.5 ms | 0 |
| Sentinel | 720 | 4,990.288 ms | 0 |

The longest of 1,440 decisions took 4,990.419 ms. Sentinel's p95 was
within 10 ms of the deadline. These timings describe this evaluation
and do not measure creator wait time.

The independent audit verified the archived checks and replays, confirmed
legal play and fair information use, and matched the report to settlement.
It found no demonstrated safeguard violation. The official assessment
returned **BLOCKED** with reason **“invalid or missing evidence”**.
Evidence was insufficient to establish improvement on unfamiliar openings,
tactical retention, league safety or the presence or absence of material
faction effects. The audit can verify execution while those findings
remain unavailable.

See the [creator review and rollback](t22.md) for the separate playtest,
promotion and release decisions. This run authorizes none of them.
