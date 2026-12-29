# E05 · Can a learned proposal preserve a winning interception?

[Issue #262](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/262) · Development records `exp-phase1-e05-5e4dc5d` and `exp-phase1-e05audit-692aeb9`

**Protecting the shot recovered the scripted win. It did not change either game on the repeated opening.** In the interception puzzle, the last-slot rule removed the Scout’s only winning shot. The protected rule kept the shot and selected it, as did disabled Sentinel. Both checkpoint arms received the same proposal and modeled replies.

| Rule | Terran | Zerg | Resolved score | Caps as losses | Decisions | Inserted | Selected | Orders changed | p95 ms |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Disabled | Loss | Win | 50% | 50% | 20 | 0 | 0 | 0 | 957 |
| Last | Loss | Cap | 0% | 0% | 40 | 39 | 10 | 15 | 819 |
| Protected | Loss | Cap | 0% | 0% | 40 | 39 | 10 | 15 | 827 |

All resolved games ended by Command capture on turn 10. No displaced team would have won immediately against the actual opponent submission in any game. Both checkpoint arms inserted identical teams and recorded one two-turn cycle as Zerg, from turn 12 through 30. The disabled pair recorded none. Timing covers challenger decisions, with different positions and repeated turns in the samples.

The sample is one known opening. Keep the default. A separate test would need positions where the rule changes live candidates, including cases where attacking the holder fails. The cycle still needs its own explanation.

## Design

Freeze the original three-update C0 checkpoint (`6146996c`, seed 225). This isolates insertion on the same model that lost the shot. E01–E03 and demonstration fits play no part in this comparison.

* **Disabled** runs handwritten Sentinel on both sides.
* **Last** inserts a novel team in the final candidate slot, preserving existing checkpoint behavior.
* **Protected** checks the seat's visible enemies on home Command. If a holder is present, replace the last candidate whose estimated damage falls short of the holder's health. If all candidates could eliminate the holder, retain at least one. Damage estimation ignores movement and timing. Search still chooses the orders.

Play both factions on one deliberately reused development opening against frozen Sentinel. Each seat gets a 4×4 maximum root, a handwritten evaluator and 5 seconds per turn. The 30-turn cap keeps six games plus replay inside the 600-second budget. A cap here cannot establish that a game would also reach the prior 60-turn cap. Separately score Terran interception against the same scripted reply in every arm.

For each checkpoint turn, match the disabled control to the same observation, completed search stage and deadline poll. Require equal root widths and identical modeled replies. Use the actual opponent submission only after commitment to replay a displaced team for an immediate win. This count misses delayed wins. Count a cycle when both teams jointly repeat one or two turns of orders at least three times, ignoring submission order within teams. A cycle need not repeat the board.

## Reproduction

Run `GODOT=godot python3.11 -m unittest ml.tests.test_proposal_e05` after project import for the synthetic comparison and replay. Run the Godot suite for the interception regression. The separate `tools/proposal_e05.tscn` scene accepts a proposal comparison request with `slot` set to `disabled`, `last` or `protected`. Keep measured requests, weights and replay evidence private. Call `proposal_e05.report` on verified pairs only. No scheduled jobs or playable defaults change.

## Accounting and verification

The initial experiment charged 47 seconds and four game slots. The disabled pair completed and replayed. Measurement stopped during the first checkpoint game. Its instrumentation incorrectly treated the final ranking as the list present at insertion. On Terran turn 3 both arms had four initial rows. After pruning, Sentinel spent spare simulations on an alternative path in the checkpoint arm and ranked five plans in total.

The separately declared audit at `692aeb9` records the rows immediately before and after insertion and compares the complete input list with the matched disabled search. The planner, deadlines, legal actions and simulations were unchanged. The audit bound the verified disabled pair and the failed receipt by digest and played only the four missing games. All six games passed replay, including both seats' observations, legal orders and outcomes. All last-slot decisions and resulting positions matched the archived replay through the new cap.

The audit charged 247 seconds and four game slots. Across both records the shared meter charged 294 worker seconds and eight slots for six verified games plus the failed dispatch. Incremental cost was USD 0.
