# E03-H2 · Does human imitation help?

**Keep the mixture as a candidate for another comparison.** Replacing four teacher decisions per batch with practice decisions reduced held-out teacher loss by 0.2375 nats and added three correct actions out of 99. This meets the [#259](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/259) loss hypothesis for this schedule. The gain came from Terran. Keep a teacher-only control in future runs.

## Matched comparison

Both C0 fits at `84feb55` used seed 225, AdamW at 0.003, 200 updates of 16 decisions and the same six rotations cycling once per six updates. We compared the last checkpoints. Both began at 2.4170 nats and 7/99 correct on the same two held-out development openings. Each used 13 worker seconds, zero games and USD 0 incremental spend. [E02](phase1-e02.md) showed that longer AdamW training could worsen held-out loss. These results apply only to the frozen rotated schedule.

For each actor in the 44 original held-out decisions, we supplied teacher orders for its teammates. We measured mean cross-entropy in nats and exact top-ranked action accuracy.

| Faction | Teacher loss | Mixed loss | Teacher correct | Mixed correct |
| --- | ---: | ---: | ---: | ---: |
| Terran | 2.5490 | 2.0089 | 13/45 (28.9%) | 17/45 (37.8%) |
| Zerg | 1.7485 | 1.7631 | 22/54 (40.7%) | 21/54 (38.9%) |
| Overall | 2.1124 | 1.8748 | 35/99 (35.4%) | 38/99 (38.4%) |

The mixture matched more short moves (23 vs 21 of 63) and fast moves (8 vs 5 of 17). Both predicted 23 attacks against 13 teacher attacks. Exact attack hits fell from eight to seven, losing one short attack. Rest hits fell from one to zero of three. Both missed all three reloads.

Only two openings and one initialization underlie the comparison. The actors share boards and successive turns, so treating 99 predictions as independent would overstate precision. The mixture also reduced teacher exposure. We cannot isolate the effect of human tactics from the change in sampling or infer playing strength. Repeat on fresh openings and multiple initializations before adopting the mixture, checking Zerg and attack selection in particular.

## Reconstructed sampling

We checked the [frozen snapshot](phase1-human-import.md) against its digest and rebuilt reservations in memory from all 19 designated recordings. The four sampling seeds corresponded one-to-one to four distinct geometries. Neither held-out seed nor its geometry matched any practice family after accounting for rotations, reflections and faction swaps.

We replayed the seeded draws in file order. Each control batch drew 16 distinct teacher decisions. The mixture kept the first 12 and used a separate random stream to select four families uniformly with replacement, then one decision uniformly within each chosen family. The plan's generic without-replacement description applies to teacher draws only.

| Source | Available decisions | Draws | Distinct sampled | Actor targets including repeats |
| --- | ---: | ---: | ---: | ---: |
| Control teacher | 132 | 3,200 | 132 | 7,635 |
| Mixed teacher | 132 | 2,400 | 132 | 5,730 |
| Practice family A | 10 | 204 | 10 | 612 |
| Practice family B | 11 | 191 | 11 | 509 |
| Practice family C | 12 | 216 | 12 | 450 |
| Practice family D | 111 | 189 | 89 | 525 |
| Practice total | 144 | 800 | 122 | 2,096 |

Practice supplied 25% of decision slots and 26.8% of sampled actor targets. Family balancing repeated the smallest family's decisions about 20 times each on average while leaving 22 decisions from the largest family unused.

## Reproduction

Use the [AI environment](checks.md) with the private batch directory, controller root and recording directory for `exp-phase1-e03-84feb55` and `exp-phase1-human-84feb55`. The read-only audit checks both completed records and final scores, reconstructs draws and compares action types without launching games or training.

```sh
python3.11 hex-strategy-game/tools/phase1_human_fit.py "$d" "$root" "$traces"
```
