# E04-C · Does longer training improve held-out performance and play?

**Retain the 200-update control for play.** The longer fit scored 56.25% in 40 fresh games. The 95% interval across opening pairs ran from 45.0% to 67.5%, so a playing advantage remains uncertain. No defaults or promotion decisions changed.

**On 1,000 decisions, SGD at 1,000 updates improved both held-out measures for all five initializations.** Against the same fits at 200 updates, mean loss fell from 2.268 to 1.365 nats and mean top-1 hits rose from 30.2 to 61.8 of 99. Each seed gained 29–34 hits and reduced loss by 0.790–1.004 nats. This schedule won the [frozen selection](#selection-before-fresh-games).

**AdamW reached competence sooner.** With 1,000 decisions, every AdamW fit met both thresholds at the first observation, 200 updates. Mean loss at 500 updates came within 0.005 nats of SGD at 1,000, with 5.4 fewer hits on average. The selection rule rewards consistent improvement over each optimizer’s own control. AdamW already had a substantially stronger control.

## Fresh development games

We froze all five 1,000-update SGD checkpoints and their matching 200-update controls before play. Each pair came from one continuous fit on 1,000 decisions. The [comparison harness](../../hex-strategy-game/tools/proposal_comparison.py) used identical Sentinel Expert search settings, a five-second budget per decision and the same proposal slot for both seats. The models swapped factions on each of 20 fresh openings, four per initialization. We reserved these games for development and excluded them from training and promotion.

| Longer checkpoint’s faction | Wins | Losses | Draws | Turn limits | Score |
| --- | ---: | ---: | ---: | ---: | ---: |
| Terran | 4 | 12 | 4 | 0 | 30.00% |
| Zerg | 16 | 3 | 1 | 0 | 82.50% |
| Both | 20 | 15 | 5 | 0 | 56.25% |

The longer fit won six opening pairs on points, tied eleven and lost three. Thirty games ended by Command capture, five by elimination and five in simultaneous Command captures. All games resolved within the 60-turn limit, so scoring turn limits as losses gave the same score and interval. The [predeclared rule](#selection-before-fresh-games) required the lower bound to exceed 50%. Resampling whole opening pairs preserves the two results from each start. The interval describes uncertainty over these openings with the five fitted models held fixed.

Each round cell gives the longer checkpoint’s result as **Terran then Zerg** on one distinct opening. W means win, L loss and D draw. Each initialization faced different openings, so the differences between rows may also reflect the starts.

| Initialization | Round 1 | Round 2 | Round 3 | Round 4 | W–L–D | Score |
| ---: | :---: | :---: | :---: | :---: | :---: | ---: |
| 225 | LW | LW | WW | DW | 5–2–1 | 68.75% |
| 226 | LD | LW | WL | LW | 3–4–1 | 43.75% |
| 227 | LW | LW | DL | WW | 4–3–1 | 56.25% |
| 228 | WW | LW | LW | LW | 5–3–0 | 62.50% |
| 229 | DW | LL | DW | LW | 3–3–2 | 50.00% |

The clearest remaining question is why the longer fit lost 12 games as Terran despite much better Terran imitation. Zerg won both games on ten openings. That makes faction swaps essential and limits what we can infer about either model from a single seat. Review the Terran losses before attributing this split to the schedule or to faction balance.

At game revision `93e5ae9`, all 20 pairs passed replay verification. We checked model identities on every turn. On turn one of each game, both Godot proposals matched the Python reference actions, with maximum absolute score error below 5 × 10⁻¹⁴ across 80 checks. The games cost 963 worker seconds and 80 game charges including 40 replays. **Total cost including training was 6,773 worker seconds and USD 0 incremental spend.** All comparisons finished within their allocations.

## Learning curves

Each entry shows mean **held loss in nats · hits out of 99** across five initializations. Scores condition on the teacher’s teammate orders. The same 44 held decisions from two openings appear in every comparison. Repeating the fit measures sensitivity to initialization with fixed batches. It cannot establish how well these gains transfer to other openings.

| Updates | 178 · SGD | 178 · AdamW | 1,000 · SGD | 1,000 · AdamW |
| ---: | ---: | ---: | ---: | ---: |
| 200 | 2.218 · 25.6 | 2.652 · 47.2 | 2.268 · 30.2 | 1.548 · 47.4 |
| 500 | 2.022 · 38.4 | 5.267 · 47.4 | 1.577 · 47.6 | 1.369 · 56.4 |
| 1,000 | 3.229 · 52.8 | 6.328 · 50.2 | **1.365 · 61.8** | 1.518 · 56.2 |
| 2,000 | 5.057 · 54.8 | 7.022 · 49.4 | 1.617 · 52.8 | 2.276 · 56.0 |
| 5,000 | 6.403 · 54.4 | 7.327 · 50.8 | 2.463 · 55.8 | 3.160 · 55.6 |

**Overfitting appeared earlier on 178 decisions.** From 500 to 1,000 updates, SGD training loss fell from 0.996 to 0.065 but held loss rose from 2.022 to 3.229. Hits still increased. Top-1 counts give no indication of how little probability a model assigns to a missed label. On 1,000 decisions the same divergence appeared later. From 1,000 to 5,000 updates, SGD training loss fell from 1.009 to 0.272 while held loss rose by 1.099 nats. AdamW’s best held loss came at 500 updates on the larger tier and at 200 on the smaller tier for every seed.

### Paired comparisons

The table shows all four schedules that qualified, plus two contrasts at 1,000 updates. Differences are first condition minus second. The spread is the sample standard deviation of five paired differences. Joint gains count seeds meeting both minimum improvements over 200 updates.

| Comparison on 1,000 decisions unless specified | Held loss change ± SD | Hit change ± SD | Joint gains |
| --- | ---: | ---: | ---: |
| SGD 500 − 200 | −0.691 ± 0.230 | +17.4 ± 10.7 | 4/5 |
| SGD 1,000 − 200 | −0.904 ± 0.096 | +31.6 ± 2.3 | 5/5 |
| SGD 2,000 − 200 | −0.651 ± 0.119 | +22.6 ± 4.1 | 5/5 |
| AdamW 500 − 200 | −0.180 ± 0.085 | +9.0 ± 3.9 | 5/5 |
| AdamW − SGD at 1,000 updates | +0.154 ± 0.134 | −5.6 ± 5.8 | — |
| 1,000 − 178 decisions, SGD at 1,000 updates | −1.864 ± 0.355 | +9.0 ± 3.8 | — |

At 200 SGD updates the larger tier had 4.6 more hits but 0.050 nats higher loss. Extending [E04-B](phase1-e04b.md) to 1,000 updates gave the larger tier an advantage on both metrics. Within that tier, both factions contributed to the improvement over 200 updates. Terran rose from 5.4 to 25.8 hits out of 45 as loss fell from 2.586 to 1.533. Zerg rose from 24.8 to 36.0 out of 54 as loss fell from 2.003 to 1.224.

### First competence and cost

First competence requires loss ≤2.0 and at least 30 hits of 99 together. Times cover elapsed fit seconds through the first qualifying observation, including scoring and saving weights. Thresholds could have been crossed between observations. The loss and hits columns use the best **five-seed mean** at any one checkpoint. Individual optima and misses are in [fits.csv](phase1-e04c/fits.csv).

| Decisions · optimizer | First qualifying update | Seconds to first competence | Misses | Lowest loss @ update | Most hits @ update | Charged worker seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 178 · SGD | 500 × 2 | 28.6–28.7 | 3/5 | 2.022 @ 500 | 54.8 @ 2,000 | 1,431 |
| 178 · AdamW | None | — | 5/5 | 2.652 @ 200 | 50.8 @ 5,000 | 1,426 |
| 1,000 · SGD | 500 × 4, 1,000 × 1 | 33.0–62.7 | 0/5 | 1.365 @ 1,000 | 61.8 @ 1,000 | 1,474 |
| 1,000 · AdamW | 200 × 5 | 14.2–15.5 | 0/5 | 1.369 @ 500 | 56.4 @ 500 | 1,479 |

All 20 fits completed through 5,000 updates for **5,810 charged worker seconds** including overhead, zero simulated games and USD 0 incremental spend. On 1,000 decisions, SGD averaged 14.5 elapsed seconds to update 200 and 64.2 to update 1,000. These are cumulative times within each fit. Each fit drew 3,200, 8,000, 16,000, 32,000 and 80,000 decisions cumulatively. Coverage at update 200 was 178/178 and 954/1,000. Both tiers reached full coverage by update 500.

## Training verification and tables

We checked the [E04-B](phase1-e04b.md) corpus, exact ordered prefix, held split and allocation against the original records. The tiers retain fixed-work Sentinel 4×4 labels and the held set retains its historical timed labels. There was no training overlap with held seeds, held observation/input pairs or held, reserved and practice opening families. For both tiers, seed 225 reproduced the earlier SGD metrics and coverage exactly at 200 updates.

The [fit harness](../../hex-strategy-game/tools/phase1_fit.py) ran at `dafe1a6`. The operator checked batch order and coverage against an independent replay, reloaded all 100 saved checkpoints, checked finite weights, reconciled faction counts and weighted losses, and matched both worker ledgers to the receipts. Private training records use the prefix `exp-phase1-e04c-`.

- [checkpoints.csv](phase1-e04c/checkpoints.csv) gives all 100 observations. Loss weights actors equally. Training has 399 actors (173 Terran, 226 Zerg) or 2,234 (976 Terran, 1,258 Zerg). Each split includes hits and actor counts overall and by faction.
- [fits.csv](phase1-e04c/fits.csv) gives charged seconds, first competence and best observations per fit.
- [contrasts.csv](phase1-e04c/contrasts.csv) gives all 16 comparisons with 200 updates, 10 optimizer and 10 dataset contrasts. Each reports five differences, mean and sample standard deviation. Training accuracy differences are fractions.

Regenerate the tables from the verified private aggregate into a new directory with the [analysis tool](../../hex-strategy-game/tools/phase1_schedules.py).

```sh
python3 hex-strategy-game/tools/phase1_schedules.py "$aggregate" "$new_directory"
```

## Frozen development protocol

For [#271](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/271), compare 20 continuous C0 fits. Reuse the ordered, nested [E04-B](phase1-e04b.md) sets of 178 and 1,000 decisions and the same 44 held decisions (99 actors). Verify hashes and exclusions before training, including held seeds, observation/input overlap and reserved and practice opening families. Preserve the teacher, representation and fixed coordinates. No additional examples or augmentation.

Cross each tier with SGD at 0.1 and AdamW at 0.003 and initializations 225 through 229 inclusive. Restart Python's Random(225) sampler for every fit. Sample 16 different indices per update, with reuse across updates. Check the cumulative batch digest at each checkpoint within each tier. Save weights at 200, 500, 1,000, 2,000 and 5,000 updates without resetting optimizer state. Record actor-weighted train and held conditional cross-entropy in nats and top-1 hits and counts overall and by faction, distinct sampled rows, draws and elapsed time. Charge actual worker time per fit including overhead.

Report the first observation with held loss ≤2.0 and ≥30% hits together, or a miss. Report lowest loss and highest hits separately, taking the earliest tied observation. Pair by seed, holding other factors fixed, for longer minus 200, AdamW minus SGD and 1,000 minus 178 contrasts. Summarize variation across initializations. Inspect train gains alongside held regressions.

## Selection before fresh games

Require all 100 observations. For each longer schedule, require **both** ≥0.01 nats lower held loss and ≥1 extra hit versus its matching 200-update control on at least four seeds individually and on average across all five. Select at most one schedule. Prefer more jointly improving seeds, then larger mean loss reduction, larger mean hit gain, fewer updates, smaller training set, then SGD. Use unrounded metrics. If none qualifies, retain controls and skip games.

Freeze the selected schedule and all five checkpoint/control pairs before play. Each seed faces its own 200-update control head-to-head on four fresh development openings, swapping factions for the return game. Use 20 distinct starts, cycling through initializations in order once per round. Apply identical Sentinel search settings and proposal insertion to both sides. Check replays. Exclude these games from training and promotion. Defaults stay unchanged.

Score wins as 1, draws and turn limits as ½, losses as 0. Report turn limits separately and repeat with limits scored as losses. Give faction results and a 95% percentile interval on the mean opening score from 10,000 bootstrap resamples of whole opening pairs with replacement using Random(225). Recommend changing the development schedule only for complete results with ≥80% games resolved before the turn limit and a primary lower bound above ½. Otherwise retain the control.

For head-to-head play, the per-initialization comparison reports label the score excluding turn limits as `resolved_only_score`. They omit same-observation search diagnostics because each model plays its own seat. Use `phase1_schedules.games` for the primary score and recommendation. It checks the ordered pair receipts against the reserved development openings and the five frozen plans, each binding both exported checkpoint hashes. The operator verifies replay and checkpoint provenance before aggregation.

## Limits

Allow 600 worker seconds per fit (12,000 total) and 3,600 worker seconds for games (40 games plus 40 replays). Apply the stricter shared daily limits, AC power, zero incremental spend and controller admission throughout. Stop on failed verification, unsafe conditions, insufficient budget or a binding cap. Mark unfinished comparisons pending. No automatic retries, campaign activation or promotion.
