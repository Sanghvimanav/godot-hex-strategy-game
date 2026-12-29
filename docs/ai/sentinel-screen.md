# Sentinel validation screen (#158)

**The owner accepted the remaining Command risk and chose to advance Sentinel unchanged to #127 planning.** The four new Command losses and the Zerg regression against retreat punish remain documented below. The owner requested no further tuning or validation screen. Balanced remains the default champion. This decision grants no authority for sealed play, promotion, release, training or a campaign.

## Readiness at the time of the screen

The subsequent [#127 confirmation](sealed-results.md) was inconclusive. The requirements below describe the pre-dispatch review.

The owner’s scope decision leaves the [independent verdict](sentinel-158/independent-review.md) and frozen record intact. Before dispatch, the [full-game gate](full-game-gate.md) requires the following steps.

1. Have the independent evaluator verify private non-overlap, review the specialist findings and document qualification for the exact screened candidate and revision. Reserve the eight exposed openings for diagnosis only.
2. Obtain independent approval of a decisive full-game suite and adapter. The [synthetic rehearsal](full-game-rehearsal.md) exercises the interface only. Verify the installed suite, legal play, hidden information and five-second Expert deadline enforcement independently.
3. Freeze the policies, rules, revision, device, mirrored sample, time and game limits and zero incremental cost. Check the complete registry and retirements. Obtain separate owner approval for the gate version, suite, reviewed screen, exact conditions digest and unique claim ID. Require successful preflight and a one-use private ledger claim before play.

## Result on 28 December 2026

The [completed Experiment record](sentinel-158/records/exp-sentinel-screen-158.json) and [evidence manifest](sentinel-158/evidence/exp-sentinel-screen-158.json) preserve the measurement at Git revision `e5f3777ea3f0a096e679b439ae22c75bb8e0d1f5`, Godot source tree `91b08b32cd6521cc22464d6d9d04b2d17fb7d270`, policy `e3090005f6d838e31d9dbb7f00b474f67f7323a9`. The record captures the decision pending review at measurement time. The [signed independent review](sentinel-158/independent-review.md) accepted the measurement and withheld qualification pending Command loss review and independent confirmation of private non-overlap.

The one supervised attempt completed 128 games in 410.91 seconds including verification on one local macOS arm64 worker with Godot 4.6.stable.official.89cea1439. Incremental cost was USD 0 total and per game. The eight distinct opening boards excluded seed metadata and matched none of the 321 declared exposed starts. The owner reported no known private overlap. This does not independently certify private non-overlap.

Across 64 matched seats Sentinel changed orders in 62 and improved the cap-as-loss score by **34.38 percentage points**. The preregistered 95% Hoeffding interval for that difference is **−61.66 to +100 points**, grouping all 16 games from each opening together. The interval includes zero, so this sample does not establish superiority. Against Balanced directly, Sentinel scored 12 wins, one draw and three losses. The two Balanced self-play caps account for the difference between that control's resolved and cap-as-loss scores.

Each row compares Balanced control → Sentinel. W/D/L/U counts wins, draws, losses and unresolved games. Scores are percentages. The last column counts paired seats with changed orders.

| Slice | W/D/L/U | Resolved | Caps as losses | Change (pp, caps as losses) | Changed |
|---|---|---|---|---:|---:|
| Overall | 19/9/34/2 → 43/5/13/3 | 37.90 → 74.59 | 36.72 → 71.09 | +34.38 | 62 |
| Terran | 7/6/18/1 → 23/3/5/1 | 32.26 → 79.03 | 31.25 → 76.56 | +45.31 | 30 |
| Zerg | 12/3/16/1 → 20/2/8/2 | 43.55 → 70.00 | 42.19 → 65.62 | +23.44 | 32 |
| Predictive | 1/2/13/0 → 10/0/3/3 | 12.50 → 76.92 | 12.50 → 62.50 | +50.00 | 15 |
| Rush | 4/4/8/0 → 9/4/3/0 | 37.50 → 68.75 | 37.50 → 68.75 | +31.25 | 16 |
| Retreat | 8/1/7/0 → 12/0/4/0 | 53.12 → 75.00 | 53.12 → 75.00 | +21.88 | 15 |
| Balanced | 6/2/6/2 → 12/1/3/0 | 50.00 → 78.12 | 43.75 → 78.12 | +34.38 | 16 |
| Mixed Force | 4/1/1/2 → 5/0/2/1 | 75.00 → 71.43 | 56.25 → 62.50 | +6.25 | 6 |
| Hydra Crossfire | 4/0/4/0 → 8/0/0/0 | 50.00 → 100.00 | 50.00 → 100.00 | +50.00 | 8 |
| Medic Hold | 2/0/6/0 → 5/2/1/0 | 25.00 → 75.00 | 25.00 → 75.00 | +50.00 | 8 |
| Scout Kite | 1/1/6/0 → 5/0/2/1 | 18.75 → 71.43 | 18.75 → 62.50 | +43.75 | 8 |
| Worker Screen | 1/5/2/0 → 6/1/1/0 | 43.75 → 81.25 | 43.75 → 81.25 | +37.50 | 8 |
| Baneling Flank | 2/2/4/0 → 4/1/3/0 | 37.50 → 56.25 | 37.50 → 56.25 | +18.75 | 8 |
| Attrition | 3/0/5/0 → 7/0/0/1 | 37.50 → 100.00 | 37.50 → 87.50 | +50.00 | 8 |
| Fester Siege | 2/0/6/0 → 3/1/4/0 | 25.00 → 43.75 | 25.00 → 43.75 | +18.75 | 8 |

No aggregate faction, family or opponent score fell more than five points on either measure. Mixed Force slipped from 75% to 71.43% on resolved games. All three Sentinel caps occurred against predictive fire, leaving 13 of 16 resolved there. These were Mixed Force and Attrition as Zerg and Scout Kite as Terran.

### Command losses and risk review

Every new loss ended in an enemy Command capture. Three occurred as Zerg. The first differing order identifies where to inspect the paired games and does not prove causality.

| Opening and tested faction | Opponent | First change | Control → Sentinel |
|---|---|---:|---|
| Mixed Force Zerg | Retreat punish | 2 | Elimination win on turn 5 → loss on turn 9 |
| Mixed Force Zerg | Balanced | 2 | Unresolved at turn 10 → loss on turn 9 |
| Worker Screen Zerg | Balanced | 3 | Simultaneous capture draw → loss on turn 6 |
| Baneling Flank Terran | Objective rush | 1 | Simultaneous capture draw → loss on turn 4 |

Zerg against retreat punish fell **12.5 points** from six wins in eight to five. Mixed Force explains the entire decline. Zerg on that opening fell from two wins in four to one, a 25-point drop counting caps as losses. Terran gains obscure these weaknesses in aggregate. In the two lost draws the opposing capture still occurred on the same turn while the friendly capture disappeared. The owner accepted this risk for planning with the measured policy unchanged.

### Work and verification

| Seat | Decisions | Root simulations | Refinement | Total | p95 ms | Maximum ms |
|---|---:|---:|---:|---:|---:|---:|
| Balanced control | 397 | 4109 | 0 | 4109 | 53.355 | 69.336 |
| Opponent · Predictive | 217 | 0 | 0 | 0 | 1.579 | 1.789 |
| Sentinel | 408 | 4707 | 73310 | 78017 | 1206.271 | 2056.186 |
| Opponent · Rush | 175 | 0 | 0 | 0 | 1.728 | 4.290 |
| Opponent · Retreat | 200 | 0 | 0 | 0 | 1.595 | 1.852 |
| Opponent · Balanced | 213 | 2143 | 0 | 2143 | 50.604 | 66.560 |

Sentinel returned 84 root-only decisions and 324 refined decisions with no refinement deadline cutoffs. It used about 19 times the control's total simulations. Every decision met the five-second deadline. All 128 boards reproduced, and original decisions independently matched in all 128 games with legal submissions. The independent reviewer recomputed the metrics from the game rows and checked the replay code and results without running new games.

## Preregistered comparison

Will Sentinel improve on Balanced on unfamiliar compact maps without incurring new specialist weaknesses? Use the exact clean revision in the frozen Experiment record for rules, tools, opponents and both arms. The version 1 roster snapshot in [the screen](../../hex-strategy-game/tools/sentinel_screen.py) separately pins the [#154 policy](sentinel-freeze.md) and checks the effective #157 settings and identity in each seat. Preserve all older league and T20 snapshots.

Use Arena v4 compact_v1 fast with existing Command objectives and family caps. Run 873000 through 873007 in order, one independent opening per family. On each, compare Balanced control with Sentinel against predictive fire, objective rush, retreat punish and Balanced, with the tested seat Terran then Zerg and control first. All 16 games per opening share one board. Reject duplicate starts and overlap with the supplied exposed inventory after removing seed metadata. Registry checks cover declared inputs only. Confirm private non-overlap independently without inspecting sealed evidence. Never substitute or extend the sample.

Use fresh GameplayAI instances, simultaneous orders, legal observation checks and resolved feedback. In Arena each search receives five seconds from before observation. Use complete decisions only. Reject overruns and failed searches. No early human submission. Balanced and Sentinel have at most 16 root simulations, four own and reply plans, eight actions per unit. Sentinel checks refinement at 4.5 seconds including observation and root. Record completed stage, root, extra and total work separately. Scripted opponents use visible information and no search. Equal clocks do not imply equal work. Log raw evidence privately.

One local AC worker, 128 games, 3,600 seconds including verification, USD 0. No retries or interim selection. Stop on the first applicable resource limit, power or storage failure, invalid evidence, changed identity or replay failure. Report complete groups from an interrupted attempt separately as incomplete. Do not use them for selection.

## Historical verification

The [registry](../../hex-strategy-game/tools/known_datasets.json) reserves this source for diagnosis only. The historical freeze and runner are preserved at the measured revision. Do not start another attempt. To audit existing evidence offline on the evidence host, use that revision's report function on the archived games and opening hashes. Verify the checksums in the manifest first. No new games or private traces are required for the public record and pool checks.

```sh
python3.11 -B -m unittest discover -s ml/tests -p test_sentinel_screen.py -k completed_screen -v
python3.11 -B -m unittest discover -s ml/tests -p test_experiment_records.py -k pool -v
```

Review report.json and the Experiment record. The worker replays recorded orders on a second board and compares each resulting state hash. Independent original planners with fresh seat memory also reproduce orders, work, cutoff, stage and feedback on the recorded trajectory. Replay uses the recorded refinement stop poll, including zero for no cutoff. Each replan must independently meet five seconds. Stage two requires at least one completed refinement row. Interrupted work still counts toward simulation totals. A different legal order fails original verification even if the board matches. This in-process check does not authenticate an external recording. Keep games.jsonl, logs and per-turn evidence private.

## Review

Score wins, draws and losses as 1, ½ and 0. Show resolved score and sensitivity with unresolved games scoring zero. The primary paired delta and 95% Hoeffding interval use the latter. Group both arms, every opponent and both factions by opening. With only eight groups the interval is conservative. Each family has one opening, so its change is diagnostic. Count paired seats with different tested orders at the first divergence. Review all new losses, family, faction and opponent declines above five percentage points on either score, specialist regressions, resolution, simulation counts, p95 and maximum latency.

The independent reviewer accepted the measurement and withheld unconditional qualification. The owner closed the scope review. At that point confirmation still required the readiness checks above.

## Exposed cases

The [Terran Command losses](sentinel-freeze.md) at 1701 and 33377 and the [Selective regressions](t20.md) remain separate diagnostic evidence. The synthetic #196 case at revision 08063d1 passes all six targeted outcomes while Baneling Flank 710013 Zerg falls from win to loss, blocking progression. Reproduce on that revision with `python3.11 -B -m unittest discover -s ml/tests -p test_mirrored_report.py -k test_six_targets_pass -v`. This does not establish measured retention by Sentinel.
