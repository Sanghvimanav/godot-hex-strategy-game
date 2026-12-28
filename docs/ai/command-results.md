# Sentinel full-game confirmation with Command · #127

**All 12 games resolved. Sentinel split the series 6–6 with Balanced.**
Sentinel scored 50%, below the 55% requirement. The 95% interval grouped
by opening was 25% to 75%. Its lower endpoint also missed the requirement
to exceed 50%. The official [gate](full-game-gate.md) returned **BLOCKED**
for “invalid or missing evidence”. Balanced remains the default champion.

Both comparisons below are historical economy results. The [V1 tactical suite](tactical-six.md) uses six separate formations without resource tiles or starting stores. Keep those checks separate from these results.

## Mirrored results

The [one-use follow-up](command-confirmation.md) ran at revision `fcc14a6`
under `full-game-v3` with [economy_command_v1](economy-command.md). Each
of six fresh openings was played twice with factions swapped. The run
retained the 60-turn cap and five-second decision limit and stopped at
the planned 12-game sample cap after 176 seconds at USD 0 incremental cost.

| Faction played | Sentinel wins–losses | Balanced wins–losses |
| --- | ---: | ---: |
| Terran | 5–1 | 5–1 |
| Zerg | 1–5 | 1–5 |
| Overall | 6–6 | 6–6 |

Ten games ended in Command capture and two in elimination. All six
Sentinel losses were Command captures. Games lasted 8–16 turns with a
median of 9.5. There were no draws or caps, so counting caps as losses
also gives Sentinel 50%. Resolution exceeded the 80% minimum. Terran
won 10 of 12 games across the two policies. Six openings leave substantial
uncertainty about how that faction split generalizes.

## Activity compared with the earlier run

| Measure | [Elimination only](sealed-results.md) | With Command |
| --- | ---: | ---: |
| Games resolved | 0/12 | 12/12 |
| Turns with movement by a surviving unit | 18/720 | 127/128 |
| Turns with health loss, including death | 30/720 | 82/128 |
| Turns with an exactly unchanged board | 429/720 | 0/128 |

More turns involved movement and health loss in the Command sample.
The runs used different openings, so the comparison cannot isolate the
effect of adding Command. The results remain separate.

## Timing and independent review

| Policy | Decisions | p95 elapsed | Missed deadlines |
| --- | ---: | ---: | ---: |
| Sentinel | 128 | 4,099.598 ms | 0 |
| Balanced | 128 | 184.459 ms | 0 |

The longest decision took 4,796.434 ms. The independent audit verified
settlement, preservation of prior evidence, legal play, each seat’s view
and timing. The available evidence could not establish tactical retention,
league safety, material faction effects or improvement on unfamiliar
openings. Those missing findings blocked the official assessment.

The attempt is consumed. [Creator feedback and owner decisions](t22.md)
remain separate from these results.
