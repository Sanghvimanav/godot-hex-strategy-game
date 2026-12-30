# Phase 2 · Predicting position value and opponent orders

**Adding value to policy scored 54.2% across six opening pairs.** The 95% interval spans 29.2% to 79.2%, so the comparison leaves playing strength unresolved. Neither arm faced an early Command rush or killed a Command occupant. The value fit reduced mean squared error for both factions but increased calibration error. Separately, learned reply ranking found more complete opposing plans, missed more individual orders and left the number of missed dangers unchanged.

## Shared reference games

All 48 games replayed identically. Both fits used the same 32 vanguard openings and held out the same 16 back-line openings from the training catalogue. The verifier checked replay identity, legal orders, original outcomes and split isolation. Earlier traces with missing winners were ineligible. The holdout may overlap earlier Phase 1 work. Turns within a game are correlated.

| Split | Games | Command wins | Elimination wins | Simultaneous captures | Turn limits | Turns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 32 | 19 | 6 | 5 | 2 | 458 |
| Held | 16 | 11 | 4 | 0 | 1 | 262 |

## L01 · [Position value](phase2-value.md) · [#263](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/263)

The [sigmoid estimator](../../hex-strategy-game/tools/phase2_value.py) predicted final seat score from the pre-commit observation. Each resolved turn contributed both seats, with a target of one for a win, zero for a loss and half for a draw. Excluding all three capped games left 676 training and 404 held examples. Longer games therefore carried more weight. We ran 300 full-batch updates at rate 0.5 with L2 coefficient 0.01. The baseline predicted each faction’s training mean, 0.313609 for Terran and 0.686391 for Zerg.

Each pair shows **baseline → learned** on the held examples. Lower is better for all three errors. Expected calibration error uses ten equal-width bins, weighted by example count.

| Seat | Examples | Mean squared error | Mean absolute error | Expected calibration error |
| --- | ---: | ---: | ---: | ---: |
| Terran | 202 | 0.196160 → 0.170838 | 0.411418 → 0.382118 | 0.051233 → 0.090918 |
| Zerg | 202 | 0.196160 → 0.187026 | 0.411418 → 0.408483 | 0.051233 → 0.113059 |
| Overall | 404 | 0.196160 → 0.178932 | 0.411418 → 0.395300 | 0.051233 → 0.092682 |

The largest error reduction came from Terran. Treat the scores cautiously as probabilities, especially for Zerg. Overall calibration pools the predictions before binning. L01 recorded errors by seat only.

## L02 · [Policy plus value in search](phase2-value.md#l02--policy-plus-value-in-the-shared-planner) · [#264](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/264)

At `298475c` both seats used the [retained policy](phase1-e04c.md) trained on 1,000 rows for 200 SGD steps, Sentinel Expert search, handwritten replies and 5,000 ms per decision. Only the challenger added L01 to nonterminal leaf scores. Each seat committed from its own observation before simultaneous resolution. We swapped factions on six fresh development openings. All 12 games replayed successfully.

| Arm | Terran W–D–L | Terran score | Zerg W–D–L | Zerg score | Overall W–D–L | Score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Policy | 1–1–4 | 25.0% | 3–2–1 | 66.7% | 4–3–5 | 45.8% |
| Policy + value | 1–2–3 | 33.3% | 4–1–1 | 75.0% | 5–3–4 | 54.2% |

Nine games ended in a single Command capture and three in simultaneous captures. Neither faction recorded an elimination or reached the 60-turn cap. Wins scored one, draws and caps half, losses zero. Resolved-only scores and scores counting caps as losses were identical to those above. The descriptive 95% percentile interval for the challenger was 29.2–79.2% under both cap rules, resampling six opening means 10,000 times with both swaps together (seed 225).

Each game below gives the challenger result, final turn and first living arrival on enemy Command by **Terran / Zerg**. A dash means the faction never arrived. Each pair score averages the two challenger results.

| Opening | Challenger as Terran | Challenger as Zerg | Pair score |
| --- | --- | --- | ---: |
| A · Deep wing | D12 · 11/11 | W12 · —/11 | 75% |
| B · Midfield | L15 · —/14 | L9 · 8/7 | 0% |
| C · Deep wing | W9 · 8/— | W11 · 11/10 | 100% |
| D · Midfield | L17 · —/16 | W9 · —/8 | 50% |
| E · Deep wing | L10 · —/9 | W10 · —/9 | 50% |
| F · Midfield | D15 · 14/14 | D11 · 10/10 | 50% |

### Command defense

Zerg arrived first alone eight times and won seven. Terran arrived first alone once and won. Three tied arrivals became simultaneous captures. No game lacked an arrival. The earliest entry was turn seven, outside the predefined rush window of turns one through five.

Each occupied turn boundary with a reply gave the defender one opportunity. A strict interception killed every prior occupant. A departure left an occupant alive elsewhere. A hold kept the same unit on Command. Entries without a reply were censored. Timing uses the individual entry turn, including re-entry.

| Defender | Early kills / opportunities | Late kills / opportunities | Late departures | Late holds allowed | Late censored |
| --- | ---: | ---: | ---: | ---: | ---: |
| Policy · Terran | 0/0 | 0/6 | 1 | 5 | 1 |
| Policy · Zerg | 0/0 | 0/3 | 0 | 3 | 0 |
| Policy + value · Terran | 0/0 | 0/5 | 0 | 5 | 0 |
| Policy + value · Zerg | 0/0 | 0/2 | 0 | 2 | 1 |

No early rate can be estimated. Across 16 late opportunities, 15 holds completed and neither arm intercepted. The critical regression check flagged no opening where value allowed a hold and policy alone killed an occupant defending the same faction. With zero kills this check cannot establish tactical safety.

**Opening B warrants review.** The replay shows the challenger as Zerg occupying Command on turn seven, ordering that unit off on turn eight as Terran entered the opposite Command, then returning on turn nine as Terran completed its hold. The departure was voluntary. The replay cannot establish whether value caused the move. The other three challenger losses were Terran games where Zerg entered alone and held on the next turn.

### Search cost and verification

| Arm | Decisions | Simulations | Total ms | p95 ms | Maximum ms | Overruns | Interruptions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Policy | 140 | 30,996 | 66,997 | 1,094.1 | 1,419.9 | 0 | 0 |
| Policy + value | 140 | 26,873 | 60,639 | 1,041.6 | 1,742.6 | 0 | 0 |

Godot matched Python policy actions on all 280 decisions with maximum absolute score error below 5.2 × 10⁻¹⁵. Of 25,032 value evaluations, the verifier sampled one projected successor on each of the 139 turns with predictions. Maximum absolute error was below 5.6 × 10⁻¹⁶. The [model failure test](../../ml/tests/test_proposal_comparison.py) checks legal rest for both live seats and rejection of invalid measured decisions. Different game states and simulation counts prevent isolating inference overhead from total latency.

## L03 · [Opponent orders](phase2-replies.md) · [#265](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/265)

The count model learned from visible enemy orders across 916 training decisions, including capped games. Both arms saw the same pre-commit observations on 524 held decisions. They used the handwritten evaluator, eight actions per actor, a 2×2 search and a five-second decision budget. The learned arm reranked candidate replies before counter conditioning. Actual orders entered the audit only after selection.

Pairs show **handwritten → learned**. Negative log likelihood (NLL) is the mean in nats per visible order, lower is better. Actor hits count exact visible orders including paths. Joint hits count decisions matching the whole opposing plan including hidden orders. Visibility refers to opposing actors issuing orders. None includes empty plans.

| Observer | Visibility | Decisions | Visible orders | Hidden orders | NLL | Actor hits | Joint hits |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Terran | Full | 104 | 308 | 0 | 2.060 → 3.117 | 196 → 120 | 13 → 11 |
| Terran | Partial | 129 | 212 | 167 | 2.154 → 3.333 | 140 → 77 | 0 → 0 |
| Terran | None | 29 | 0 | 78 | — | — | 0 → 0 |
| Terran | All | 262 | 520 | 245 | 2.099 → 3.205 | 336 → 197 | 13 → 11 |
| Zerg | Full | 156 | 252 | 0 | 3.420 → 2.955 | 96 → 124 | 28 → 72 |
| Zerg | Partial | 57 | 83 | 66 | 2.461 → 2.821 | 50 → 43 | 0 → 0 |
| Zerg | None | 49 | 0 | 102 | — | — | 4 → 4 |
| Zerg | All | 262 | 335 | 168 | 3.183 → 2.922 | 146 → 167 | 32 → 76 |
| Both | All | 524 | 855 | 413 | 2.523 → 3.094 | 482 → 364 | 45 → 87 |

All 42 net additional joint hits came from full visibility. With partial visibility, neither arm matched a complete plan. The simulator audited each selected plan once against the actual orders. A missed danger counts an absent joint reply that caused immediate defeat, enemy presence on our Command or a casualty, at most once per decision.

| Observer | Visibility | Changed reply sets | Changed choices | Missed dangers | Simulations | Decision time (total ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Terran | Full | 94 | 32 | 41 → 42 | 395 → 389 | 1532.8 → 1559.0 |
| Terran | Partial | 116 | 27 | 43 → 43 | 491 → 483 | 1076.0 → 1093.7 |
| Terran | None | 0 | 0 | 5 → 5 | 58 → 58 | 264.2 → 264.7 |
| Zerg | Full | 132 | 10 | 23 → 22 | 598 → 541 | 1986.7 → 1991.3 |
| Zerg | Partial | 34 | 4 | 5 → 5 | 218 → 215 | 654.4 → 656.9 |
| Zerg | None | 0 | 0 | 4 → 4 | 98 → 98 | 418.3 → 417.2 |
| Both | All | 376 | 73 | 121 → 121 | 1858 → 1784 | 5932.4 → 5982.8 |

Each arm faced 26 Command threats and 61 immediate losses. Casualty turns fell from 104 to 103. These one-turn audits cannot show which losses were avoidable or whether the new choices would win more games.

## Private records and accounting

The operator charged the shared generation once. The first value attempt stopped before fitting because Godot encoded integer seeds as floating-point numbers. The [loader correction](../../hex-strategy-game/tools/phase2_data.py) accepted exact integral values for catalogue lookup while preserving the original traces. All 48 pairs passed validation before the separately authorized fit. The failed receipt remains separate.

The first L02 attempt failed checkpoint digest verification at settlement. Its charges remain in both ledgers. All L02 results above come exclusively from the separately authorized fresh comparison.

| Step | Charged seconds | Launches including replays |
| --- | ---: | ---: |
| Generation and replay | 211 | 96 |
| Interrupted value preparation | 2 | 0 |
| Corrected value fit | 4 | 0 |
| Opponent fit and audit | 17 | 1 |
| Invalidated comparison | 286 | 24 |
| Verified fresh comparison | 304 | 24 |
| Total | 824 | 145 |

Both ledgers settled with zero reservations and USD 0 incremental cost. The [controller](research-controller.md#v2-bounded-local-work) stopped after the checks. Gameplay defaults and promotion status remain unchanged.

Fixed board sides, shared search, a single policy initialization and six development openings leave faction balance and generalization unresolved. Keep the balance investigations queued. Phase 3 self-improvement requires owner review and separate activation.
