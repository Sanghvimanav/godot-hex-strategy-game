# Balanced replay · #108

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
