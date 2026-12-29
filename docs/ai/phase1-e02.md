# E02 · How long should C0 train?

**Keep SGD at 0.1 for 200 updates as the fixed-coordinate loss baseline.** Its held-out loss improved by 0.4811 nats over three matched minibatch updates. AdamW at 0.003 fit the training actions much better, but missed its predeclared objective of beating SGD on held-out loss at update 200. Its held-out loss rose by 1.2593 nats relative to SGD despite 17 more correct predictions.

The two AdamW rotation comparisons remain useful under their frozen schedules. Their conclusions apply to that schedule. A shorter AdamW fit merits a fresh test on other openings. Selecting step 50 now would reuse the same two openings for selection and assessment.

## Original three-update reference

The archived C0 at `1e165f4` used three **full-batch** SGD updates at 0.1 with seed 225. Rescoring the final export on its entire 178-decision training corpus gave **2.4319 nats and 47/413 correct (11.4%)**. Both E02 held-out openings were in that training set, so this reference has no held-out result. The three-update rows below use different batches and a smaller training set.

## Matched minibatches

After [E01](phase1-e01.md), both arms at `84feb55` initialized C0 with seed 225. Both used the same ordered 132 nonempty decisions from six openings, omitting two empty teams. Two other development openings supplied 44 held-out decisions. A separate Python random generator seeded with 225 drew 16 distinct decisions per update in each arm. The batch sequence was identical because the ordered input, sampler and seed matched. Neither arm rotated the board. We compared optimizer and learning rate together.

For each actor, we held teammate orders at their teacher choices. Each actor counted once toward mean cross-entropy in nats and top-1 accuracy. The horizontal axis spaces the six recorded update counts equally.

![AdamW training loss falls rapidly while held-out loss rises after 50 updates. SGD improves more slowly.](phase1-e02.svg)

| Updates | SGD train | SGD held | AdamW train | AdamW held |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 2.4368 · 11.1% | 2.4170 · 7.1% | 2.4368 · 11.1% | 2.4170 · 7.1% |
| 3 | 2.4366 · 11.8% | 2.4168 · 7.1% | 2.4241 · 29.9% | 2.4043 · 33.3% |
| 25 | 2.4354 · 16.2% | 2.4156 · 18.2% | 1.7672 · 32.8% | 1.8520 · 33.3% |
| 50 | 2.4333 · 18.8% | 2.4133 · 22.2% | 1.3414 · 53.8% | 1.5984 · 43.4% |
| 100 | 2.4211 · 25.2% | 2.4011 · 29.3% | 0.8229 · 74.2% | 1.9091 · 41.4% |
| 200 | 1.7700 · 33.8% | 1.9357 · 31.3% | 0.2701 · 90.8% | 3.1950 · 48.5% |

## Final checkpoints by faction

| Split | Faction | SGD loss | SGD correct | AdamW loss | AdamW correct |
| --- | --- | ---: | ---: | ---: | ---: |
| Train | Terran | 2.2164 | 13/121 | 0.2485 | 111/121 |
| Train | Zerg | 1.4901 | 93/193 | 0.2837 | 174/193 |
| Held | Terran | 2.4665 | 5/45 | 3.8585 | 23/45 |
| Held | Zerg | 1.4934 | 26/54 | 2.6421 | 25/54 |

Both runs finished with finite losses. AdamW gained 18 held-out Terran hits and lost one Zerg hit relative to SGD. Its loss worsened on both factions. Correct rankings can coexist with severe penalties for confident mistakes. The widening gap after step 50 is consistent with overfitting. One initialization and two correlated groups of held-out decisions cannot establish a stable optimizer preference or playing strength.

## Reproduction

For [#256](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/256), each private record (`exp-phase1-e02sgd-84feb55` and `exp-phase1-e02adam-84feb55`) charged 12 worker seconds, zero games and USD 0. Both final checkpoints remain private. With the batch directory and controller root, run from the repository root using the [AI environment](checks.md).

```sh
python3 hex-strategy-game/tools/phase1_score.py "$d" "$root" e02sgd e02adam
```

The scorer checks the completed records, manifests, plans, receipts, corpus, protocol and saved files. It reconstructs the split and verifies the actor-weighted faction scores against each final curve entry. Earlier points come directly from the archived curves. For the original reference, use the exported C0 digest from the private `exp-v22a-fit-1e165f4` manifest with `spatial_policy._load`, then call `phase1_score.score` on the combined splits. Empty teams contribute zero actors.
