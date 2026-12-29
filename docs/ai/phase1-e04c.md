# E04-C · Does longer training improve held-out performance and play?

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
