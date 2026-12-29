# Balanced replay · #108

> **Phase 1 update.** The [owner-designated demonstrations](v2-learning.md#phase-1-experiments) supersede the historical training exclusion below for this generation. The old benchmark remains reproducible. Its results cannot assess models trained on these openings.

The [runner](../../hex-strategy-game/tools/run_human_playtest_benchmark.sh)
exports only the Godot project from the [original opponent](original-opponent.md)
at `4550cd3e1121f97703af5c39ebc172fd3b029780`. It adds a diagnostic scene,
its script and the local [dataset registry](../../hex-strategy-game/tools/known_datasets.json).
This keeps later command-hex adjudication changes out of historical comparisons.
The seven recordings belong to development only. Training and independent
confirmation are forbidden, including the tutorial.

## Replay locally

Run from the repository root with Godot 4.6 and the seven local recordings.
The output directory must be new. The optional second argument overrides
`user://arena_playtests`. Only the seven registered trace hashes are accepted.
Unrelated recordings and duplicate copies do not count.

```sh
export GODOT=godot
out=$(mktemp -d)
hex-strategy-game/tools/run_human_playtest_benchmark.sh "$out/replay"
cat "$out/replay/manifest.json"
cat "$out/replay/decisions.jsonl"
```

For the end-to-end test set `ARENA_PLAYTESTS` to the local directory containing
the session folders and run `python3 -m unittest ml.tests.test_human_playtest_benchmark`.
This test skips without the private data path. Keep generated results local.

## Reconciliation with [#77](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/77)

At `bf57e4e`, the seven fixture records matched both sides’ local orders on
all 40 turns. We reused the scene and the exploratory/adversarial partition.
The exploratory game was the first 1701 game with a Terran human, turns 1–5.
The replay starts each scored turn from its own recorded state, avoiding
accumulated differences from reconstructing earlier turns. The local traces
include recorded worst scores missing from that fixture. No player orders
or states are bundled here.

Each row reports the seed, AI faction and one-based turn (the earlier fixture
used a zero-based index). GameplayAI sees only the pre-turn state, factions
and recorded Balanced settings. Compare ordered actions exactly and allow
an absolute worst-score difference of 1e-8 for JSON rounding. A mismatch
produces a nonzero exit and a row identifying the difference.

## Results

Two runs with Godot 4.6.stable.official.89cea1439 reproduced all 35 scored
decisions after excluding the five tutorial turns.

| Seed | AI faction | Scored turns | Action differences | Worst-score differences |
|---|---|---|---:|---:|
| 1701 | Zerg | 1–4 | 0 | 0 |
| 1701 | Terran | 1–6 | 0 | 0 |
| 17539 | Zerg | 1–4 | 0 | 0 |
| 17539 | Terran | 1–7 | 0 | 0 |
| 9620 | Zerg | 1–8 | 0 | 0 |
| 9620 | Terran | 1–6 | 0 | 0 |

The second replay used 338 search simulations. Median search took 22.841 ms
and the 34th sorted time (p95) was 38.013 ms. This offline run imposed no
deadline and other local tests were active. These observations check replay
fidelity only and cannot establish match strength.

## Missed attacks · [#109](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/109)

Use the same command and data above. Each local decision now includes
the following comparisons under the original elimination-only evaluator.
The command-hex loss on 1701 Terran stays outside the five eliminations.

* Freeze the original ranked own plans (index 0 is the choice) and generate
  Balanced’s 16 enemy plans once. Terran on 9620 turns 4–6 generated only
  one own plan each. Keep it once. The other 32 positions each supplied four.
* Score every cell in the 131 × 16 total, including the 65 rows cut short
  live. Each plan has ordered `source_scores`, `source_worst`, `worst4`,
  `worst8` and the live response count. The two retained lists index those
  same columns from zero. Reapply the frozen search comparator to complete
  rows, checking the four-reply decision and reporting the winning plan
  indices for eight and sixteen replies in `fixed8` and `all_replies`.
* Separately rerun GameplayAI with eight replies (`live8`). This expands
  the source to 32 and can change own proposals. A plan index of −1 means
  the new choice was outside the original shortlist.
* Reveal the human orders only after all choices. Score each original plan
  and the wider choice against them. A modeled outcome covers the actual
  downside if it scores at most 0.10 points higher (the #77 tolerance)
  or also eliminates the AI. Different orders can count equally.

### Five elimination turns

Scores are for the original choice. “Safe” counts own plans with no lethal
reply among all 16. “Survive” counts plans surviving the recorded human
orders. The last column gives survival against those orders after changing
the selection. Fixed eight and live eight chose the same plan on all five.

| Seed · AI · turn | Worst 4 | Worst fixed 8 | Worst 16 | Actual | Safe | Survive | Eight |
|---|---:|---:|---:|---:|---:|---:|---|
| 1701 Zerg 4 | −433.3 | −477.8 | −477.8 | −100650 | 4/4 | 3/4 | Survives |
| 17539 Zerg 4 | −328.8 | −100650 | −100650 | −100650 | 0/4 | 1/4 | Survives |
| 9620 Zerg 8 | −909.3 | −101170.7 | −101170.7 | −101170.7 | 1/4 | 0/4 | Dies |
| 17539 Terran 7 | −101096.4 | −101096.4 | −101096.4 | −101096.4 | 0/4 | 0/4 | Dies |
| 9620 Terran 6 | −101082.1 | −101082.1 | −101082.1 | −101082.1 | 0/1 | 0/1 | Dies |

* **1701 Zerg** missed lethal fire even in the source. A worse nonlethal
  outcome pushed plan 0 below plan 1, whose minimum stayed at −456.5.
  This explains the save without crediting lethal prediction.
* **17539 Zerg** discarded all four lethal replies to plan 0 (indices
  1, 4, 7, 10). Eight restored index 1. Plan 1 survived the actual attack
  and the eight, though source replies 9 and 10 could still kill it.
* **9620 Zerg** discarded five lethal replies to plan 0. Eight restored
  index 1 and picked plan 1. Even the full pool missed lethal fire against
  that alternative. All four died to the actual attack.
* **17539 Terran** already saw a lethal reply at index 0. None of the four
  options escaped the human attack. Look earlier, including turn 6.
* **9620 Terran** had just one option. Search already saw elimination, even
  on turn 5 when the human did not inflict it. Inspect proposals before turn 4.

### Ranking and uncertainty

Across the 35 original choices, 23 had equivalent downside retained, five
lost it during selection and seven lacked it in the source. These counts
include positions without a better own plan. The mutually exclusive
`attribution` labels prioritize no surviving own option (3), then no
hindsight regret over 0.10 raw points (19). Among the other 13, six lacked
a reply in the source, three discarded it and four showed ranking regret
despite covered downside. These four remain unresolved (Terran 1701 turn 2,
17539 turns 3 and 6, 9620 turn 2). For example, another plan earned 83.66
more on 17539 turn 3 against the actual orders. Every completed four-reply
ranking agreed with live search. Hindsight alone cannot establish a comparator
bug, the right risk preference or whether a fifth own option could escape.

For sensitivity, a 75-point cutoff leaves seven regrets including three
discarded replies, matching the earlier headline counts. This illustrative
cutoff does not establish the threshold used in #80.

Fixed eight changed three choices. Live eight changed four, including a new
own plan on 9620 Zerg turn 1. A Godot 4.6 local run used 338 and 650 live
simulations respectively for Balanced and live eight (median/p95 of
23.2/38.5 and 43.7/64.0 ms, no deadline). Offline work added 2,096 matrix
cells and 166 actual-order simulations. Two one-turn saves on familiar
positions give no estimate of match wins. No policy or default changed.
