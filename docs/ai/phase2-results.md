# Phase 2 · Predicting position value and opponent orders

**Test the value model in search with handwritten replies.** The value fit reduced mean squared error for both factions but increased calibration error. The learned reply ranking found more complete opposing plans, yet missed more individual orders and left the number of missed dangers unchanged. Neither result establishes stronger play or better defense against Command rushes.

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

| Step | Private experiment ID | Charged seconds | Launches |
| --- | --- | ---: | ---: |
| Generation and replay | `exp-phase2-generation-7d71a5d` | 211 | 96 |
| Interrupted value preparation | `exp-phase2-value-8295a7d` | 2 | 0 |
| Corrected value fit | `exp-phase2-value-ef2c73a` | 4 | 0 |
| Opponent fit and audit | `exp-phase2-replies-ef2c73a` | 17 | 1 |
| Total | | 234 | 97 |

Both ledgers settled with zero reservations and USD 0 incremental cost. The [controller](research-controller.md#v2-bounded-local-work) stopped after the checks. The completed records retain private evidence manifests and verified checkpoints. Gameplay defaults and promotion status remain unchanged.
