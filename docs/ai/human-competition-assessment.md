# Human competition assessment

> **Phase 1 update.** The [owner-designated demonstrations](v2-learning.md#phase-1-experiments) supersede the historical training exclusion below for this generation. The old benchmark remains reproducible. Its results cannot assess models trained on these openings.

The historical [Balanced benchmark](human-playtest-benchmark.md) uses seven familiar games at revision `4550cd3`. Excluding the five-turn tutorial leaves six human wins on three openings, one from each side per opening. This small sample identifies tactical failures. It cannot estimate strength against a population. Keep all seven recordings private and restricted to development diagnostics. Exclude them from training and independent confirmation.

## Replaying the 35 positions on this checkout

The initial December 2026 study replayed each position independently at the original revision. Search chose orders before seeing the opposing orders. The offline probe then scored the chosen plan against the recorded reply. At 4×4, all 35 original decisions and worst-case scores reproduced. Timing figures are single-run observations on small positions with unit definitions preloaded.

| Own × enemy plans | Orders changed vs recorded | Immediate eliminations avoided out of five | Median search | p95 search |
|---|---:|---:|---:|---:|
| 4×4 | 0 | 0 | 21.7 ms | 35.0 ms |
| 4×5 | 2 | 1 | 26.2 ms | 41.1 ms |
| 4×8 | 4 | 2 | 40.0 ms | 60.0 ms |
| 4×16 | 6 | 2 | 69.8 ms | 99.8 ms |

Widening to eight replies avoided two immediate eliminations. The other three remained losses on that turn. Search width can also affect proposal generation, so the comparison cannot isolate reply selection or show improved full-game strength. Use the [fixed-pool analysis](human-playtest-benchmark.md) to distinguish missing replies from poor ranking. See the [comparative research](competitive-ai.md) for other approaches.

## Human strength claims

Use fresh independent games and report uncertainty by player. The [implementation plan](implementation-plan.md#later-milestones) describes a proposed pilot. Keep human parity separate from [full-game promotion](../adr/0020-full-game-promotion-evidence.md).
