# E03 · Does rotation help on unfamiliar openings?

**Cyclic training reduced mean loss across the six frames from 7.9205 to 2.1732 nats per actor.** This supports the frozen hypothesis on these two development openings. The tradeoff was lower top-1 accuracy in the original frame, where C0 matched 35 of 99 teacher actions instead of 48. Accuracy improved in every other frame.

## Matched comparison

At `84feb55`, both [E02 AdamW](phase1-e02.md) and E03 initialized C0 with seed 225 and trained for 200 updates at 0.003. The same ordered 132 nonempty decisions from six openings and a separate sampler seeded with 225 gave both arms the same 16 decisions per update, sampled without replacement within the batch. Two empty teams supplied no targets. E03 alone rotated each batch by the zero-based update number modulo six, starting at 0°. The first two frames got 34 updates each and the others 33 each. Neither arm selected an earlier checkpoint.

The holdout contains **44 distinct team decisions** with 99 actor targets. The table gives each decision equal weight by averaging cross-entropy in nats and top-1 hits over its actors, conditional on teacher teammate orders. Each mean averages views of the same decisions. The five rotated frames exclude the original.

| Frame | Fixed loss | Cyclic loss | Fixed accuracy | Cyclic accuracy |
| --- | ---: | ---: | ---: | ---: |
| Original | 2.8087 | 2.0640 | 54.9% | 40.5% |
| 60° | 10.7191 | 1.9591 | 17.0% | 47.7% |
| 120° | 9.4008 | 2.1907 | 15.5% | 42.8% |
| 180° | 6.0457 | 2.1406 | 20.8% | 39.0% |
| 240° | 12.1745 | 2.1426 | 8.0% | 48.1% |
| 300° | 9.5164 | 2.1338 | 21.2% | 41.3% |
| Five rotated frames | 9.5713 | 2.1133 | 16.5% | 43.8% |
| All six frames | 8.4442 | 2.1051 | 22.9% | 43.2% |

The archived metric weights every actor equally. Original loss fell from 3.1950 to 2.1124, while accuracy fell from 48.5% to 35.4%. Across the five rotated frames, loss fell from 8.8656 to 2.1854 and accuracy rose from 19.0% to 40.2%. Across all six, accuracy rose from 23.9% to 39.4%.

These results support testing rotation further. Fixed AdamW overfit in E02, and even cyclic AdamW's original loss exceeded fixed SGD's 1.9357. One initialization and two openings cannot establish a reliable gain on new maps. No games tested playing strength or promotion eligibility.

## Verification

From the repository root with the [AI environment](checks.md), private batch directory and controller root, run the read-only check for [#257](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/257).

```sh
python3 hex-strategy-game/tools/phase1_rotation.py "$d" "$root"
```

The scorer verified both completed records, identical ordered splits and all six archived final scores for each checkpoint. It created views only after partitioning by opening. Inverting each frame restored the observation channels including both Commands, entities and effects, ordered paths, endpoints and splash cells. All 5,255 legal options decoded to their original orders and all 413 teacher labels retained their targets. The private records `exp-phase1-e02adam-84feb55` and `exp-phase1-e03-84feb55` charged 12 and 13 worker seconds respectively, zero games and USD 0.
