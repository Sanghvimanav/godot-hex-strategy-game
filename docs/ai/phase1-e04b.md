# E04-B · Does a larger training set help at 200 updates?

**Use 1,000 decisions for the next optimization comparison and keep the 178-decision control.** At 200 updates, 1,000 decisions gave the most held-out hits (31 of 99), while 178 gave the lowest loss (1.9983 nats). At 20,000, the model got 28 right and loss rose to 2.2734. No larger tier improved both metrics over 178.

**Time to competence remained unresolved.** None of the four fits reached 30% held-out accuracy and loss at most 2.0 together at any recorded step. Each reached its highest observed accuracy at update 100 and lowest loss at 200. Peak accuracy was 32/99 for the three smaller samples and 31/99 for the largest. At the final step, the 1,000-row fit gained nine Zerg hits and lost four Terran hits compared with 178.

The [#261](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/261) comparison held optimization work at 3,200 draws. Just 14.6% of the largest sample contributed to updates, compared with 95.4% at 1,000. More available data did not produce a consistent improvement at this budget. Test a longer schedule across multiple initialization seeds using the existing data before generating more. A larger sample may behave differently when training covers more of it.

## Held-out learning curves

Each cell gives mean loss in nats, correct predictions out of 99 actors and elapsed fit seconds at that observation. Timing includes metric collection. Every fit ends at update 200.

| Updates | 178 decisions | 1,000 decisions | 5,000 decisions | 20,000 decisions |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 2.4170 · 7 · 0.97s | 2.4170 · 7 · 1.92s | 2.4170 · 7 · 11.09s | 2.4170 · 7 · 38.72s |
| 3 | 2.4169 · 11 · 1.35s | 2.4169 · 10 · 3.08s | 2.4169 · 5 · 16.58s | 2.4169 · 6 · 58.99s |
| 25 | 2.4156 · 29 · 2.62s | 2.4159 · 23 · 5.20s | 2.4158 · 18 · 23.15s | 2.4159 · 21 · 80.33s |
| 50 | 2.4141 · 31 · 4.01s | 2.4145 · 29 · 7.42s | 2.4141 · 29 · 29.86s | 2.4145 · 29 · 101.76s |
| 100 | 2.4069 · 32 · 6.53s | 2.4084 · 32 · 10.78s | 2.4069 · 32 · 37.73s | 2.4099 · 31 · 124.89s |
| 200 | 1.9983 · 26 · 11.35s | 2.1288 · 31 · 16.49s | 2.0996 · 25 · 48.17s | 2.2734 · 28 · 151.03s |

## Final checkpoint by faction

| Decisions available | Drawn at least once | Train loss | Held Terran loss · hits | Held Zerg loss · hits | Charged fit seconds |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 178 | 178 | 1.9201 | 2.2519 · 9/45 | 1.7870 · 17/54 | 12 |
| 1,000 | 954 | 2.1635 | 2.4529 · 5/45 | 1.8587 · 26/54 | 17 |
| 5,000 | 2,356 | 2.1993 | 2.3316 · 7/45 | 1.9063 · 18/54 | 49 |
| 20,000 | 2,926 | 2.3557 | 2.5267 · 7/45 | 2.0623 · 21/54 | 152 |

## What changed

All four tiers used the same fixed-work Sentinel 4×4 root teacher without refinement. The historical 178-row collection used timed search and includes the two evaluation openings. We kept the original comparison size and drew new training examples. The 44 held decisions (99 actor targets) are the same as in [E02](phase1-e02.md). Their historical labels also test transfer from fixed-work to timed search.

We pooled 184 verified decisions from [E04-A](phase1-e04a.md) with new reference games and exploratory games from the same starts. Each new start had an independent replay for each game. Exploration supplied only post-divergence examples with greedy labels. No narrow, augmented, empty or human examples counted. We checked **zero overlap** for each tier with the two held seeds, held opening geometries and held observation/input pairs. We also excluded evaluation, other reserved and local playtest geometries across rotations, reflections and faction swaps.

We [ordered](../../hex-strategy-game/tools/phase1_scaling.py) distinct decisions by SHA-256 of observation, inputs and target team. The initial pool contained 1,481 decisions. Each extension preserved the entire existing order and appended new examples in hash order. We verified that every smaller tier is an exact prefix of each larger one.

We chose SGD at 0.1 before generation because it gave lower held loss at 200 updates in E02. Each C0 fit used seed 225 for initialization and sampling. Each update drew 16 distinct rows with reuse across updates. Scores weight actors equally and condition on teacher teammate orders. Each fit stopped at update 200 with no checkpoint selection. The predeclared competence threshold required held loss at most 2.0 nats and top-1 accuracy at least 30% at the same observation.

The first increase adds decisions from the same 26 starts. The second adds 74 starts. Before the 5,000 fit, we required improvement in either final loss or hits over 1,000 and at least 40% coverage to proceed to 20,000. Loss fell by 0.0292 nats and coverage reached 47.1%. The final extension allowed two batches of up to 170 fresh starts each. We stopped at the first completed pair of vanguard and back-line starts reaching the target.

## Data generation and cost

| Generation batch | New starts | New reference decisions | New exploration decisions | Game charges incl. replay | Worker seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| [E04-A](phase1-e04a.md) pilot, including narrow diagnostic cost | 2 | 42 | 142 | 12 | 25 |
| Initial generation | 24 | 631 | 666 | 96 | 204 |
| Extension to 5,000 | 74 | 2,014 | 1,608 | 296 | 625 |
| Extension to 20,000, first batch | 170 | 5,184 | 4,574 | 680 | 1,477 |
| Extension to 20,000, second batch | 116 | 2,711 | 2,433 | 464 | 945 |

After removing duplicates across batches, the pool contained 20,005 unique observation/input pairs. The four fits cost 230 worker seconds in total. The four new generation batches cost 3,251 worker seconds and 1,536 game charges, including 768 replays. The earlier pilot was charged separately. Of the 768 new games, 27 reached the turn limit.

| Tier | Distinct starts | Largest start | Vanguard / back line | Reference / exploration |
| ---: | ---: | ---: | ---: | ---: |
| 178 | 26 | 18 | 101 / 77 | 79 / 99 |
| 1,000 | 26 | 98 | 542 / 458 | 450 / 550 |
| 5,000 | 100 | 146 | 2,494 / 2,506 | 2,636 / 2,364 |
| 20,000 | 386 | 153 | 9,684 / 10,316 | 10,580 / 9,420 |

The largest start fell from 10.1% of the smallest sample to 0.8% of the largest. Results depend on this particular sample and initialization. Two development openings cannot establish playing strength.

## Verification

The private records use prefix `exp-phase1-e04b-`. The initial generation and two fits have suffixes `gen-6216a81`, `178-6216a81` and `1000-6216a81`. The extensions and their fits have suffixes `gen-f396962`, `5000-f396962`, `gen-20ka-f396962`, `gen-20kb-f396962` and `20000-f396962`.

We verified the evidence manifests, retained snapshots, final weights and agreement between both accounting ledgers. We rescored the final checkpoints with [the actor scorer](../../hex-strategy-game/tools/phase1_score.py) and checked the aggregate and faction results against the curves. Earlier points come from recorded curves. Fit times include preparation and metric collection. Receipts also include admission and retention overhead, rounded up to whole seconds. Incremental spend was USD 0.

Run the focused checks with the [AI environment](checks.md).

```sh
python3 -m unittest ml.tests.test_phase1_scaling ml.tests.test_phase1 ml.tests.test_phase1_generation
```
