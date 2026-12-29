# E01 · Can C0 memorize a small sample?

**Yes.** C0 ranked all 82 teacher actions first after 200 updates, passing the predeclared 95% threshold for [#255](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/255). This permits the [E02 optimizer comparison](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/256). It establishes neither generalization nor playing strength.

## Frozen test

At revision `84feb55`, we excluded two development openings and took the first 32 distinct nonempty decisions in the remaining corpus order. The private plan froze the ordered row digest and the corpus containing the selected teacher orders. We initialized C0 with seed 225 and used the full sample for each of 200 AdamW updates at learning rate 0.003. We used the final weights regardless of earlier scores.

For each actor, we kept the other actors’ teacher orders fixed and scored that actor’s legal choices. Every actor contributed equally to mean cross-entropy in nats and top-1 accuracy. An entire team choosing its own orders is a different test.

| Updates | Cross-entropy | Correct actors | Accuracy |
| ---: | ---: | ---: | ---: |
| 0 | 2.463867 | 9/82 | 11.0% |
| 3 | 2.443045 | 32/82 | 39.0% |
| 25 | 1.296201 | 40/82 | 48.8% |
| 50 | 0.263778 | 73/82 | 89.0% |
| 100 | 0.000462 | 82/82 | 100% |
| 200 | 0.000059 | 82/82 | 100% |

## Verification

We reconstructed the sample and checked its ordered digest and 32 unique row IDs. At initialization and with the saved final weights, we summed the [reference loss](../../hex-strategy-game/tools/spatial_policy.py) over decisions and divided by 82. Both means matched the [training curve](../../hex-strategy-game/tools/phase1_fit.py) within 1e-12.

The private record `exp-phase1-e01-84feb55` completed on 29 December 2026. The evidence manifest, checkpoint digest, receipt and both accounting journals agreed. The worker used 21 seconds, zero games and USD 0 incremental spend.
