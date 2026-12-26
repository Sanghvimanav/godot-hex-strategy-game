# Matched weakness report (#136)

Use [weakness_report.py](../../hex-strategy-game/tools/weakness_report.py) locally after play.
Each consecutive pair is a control followed by its trial. The original
[T20 screen](t20.md) can be checked without running Godot or starting any games.

```bash
out="$(git rev-parse --git-common-dir)/arena-evidence/v1.4/screen"
python3 hex-strategy-game/tools/weakness_report.py "$out"/exp-t20-{predictive,rush,retreat,balanced}-{control,selective}
T20_SCREEN="$out" python3 -m unittest ml.tests.test_weakness_report
```

For completed [development experiments](research-controller.md), use
`python3 hex-strategy-game/tools/weakness_report.py --root "$private_root" exp-control exp-trial`.
This uses the controller's report and verified replay for every game. The
screen adapter accepts registered validation catalogs with recorded states
and checks T20 against the original evidence digests. Keep the output local.
Only experiment and game IDs, approved opponent labels and derived diagnostics
are needed. No orders, states or human traces leave the replay reader in the
report. Never supply sealed or human data. No planner consumes this output.

The two arms need identical openings, starts, seats, opponent, rules, execution
conditions and first-turn widths. Each arm must use a consistent revision
and tested policy throughout. Replay references are [experiment ID, game ID].
Reusing either replay reference invalidates a comparison. Distinct experiment
pairs may repeat the same opening with identical starts. The first display
name for an effective opponent labels all its aliases. The league and
weakness reader both ignore disabled flags when matching policies.
Inspect both IDs at the first turn with a different revealed joint order,
ignoring list order. Divergence identifies the first observed change and
leaves the cause unknown. Changed losses with identical orders fail the report.

## Reading the results

Match score uses resolved games. The separate caps-as-losses column preserves
T20 screening sensitivity. An investigation flag means a resolved decline
strictly greater than five percentage points. A null means unavailable.
Worst matchups are tied lowest resolved trial scores by opponent and faction.

Review all new losses. Supply a local JSON array via `--findings FILE` with
one object per audited finding, for example

```json
[{"experiment_id":"exp-trial","game_id":"worker_screen-s630004-challenger-zerg","finding":"critical_tactical_failure"}]
```

A confirmed critical tactical failure or `material_latency_regression` blocks
advancement even on an unchanged result. Use the experiment's predeclared
materiality standard. Any trial decision over 5,000 ms also blocks. An
`illegal_action` or `hidden_information_leak` finding rejects the report,
as do unrecognized findings and unmatched IDs. The reader checks recorded
violations and relies on the execution audit for legality, fairness and
criticality. Empty blocks provide no clearance for promotion.

Ranking groups overlapping hypotheses by one-based new-loss indices.
Review command defense for captures and retreat punishment against that
specialist. Check the tested faction's forecasts when its orders changed,
Terran positioning when those orders include movement and focus fire when
same-cell attack concentration changed. Same-cell attacks count multiple
attack orders to one endpoint, regardless of hits. Retreats use T20's
postgame distance measure when states exist. Capture totals include
simultaneous holds. No claim of preventability, coordination or forecast
accuracy follows from these proxies.

Each loss retains its own replay links. Frequency counts distinct opponent,
opening and faction combinations for the hypothesis. Average former wins
and points lost over the matching losses within each combination before
summing. Match results, timings and other measures still include all games.

Reserve one observation of the hypothesis per affected combination.
`repeat_attempts` counts all other matched attempts on those combinations,
including unchanged outcomes. `verified_repeats` counts those showing the
same hypothesis on another new loss. Their ratio is
`reproduction_frequency`, null without reruns. This describes recurrence
conditional on observing a loss and cannot confirm its cause.

Priority is (frequency + twice the points lost) × (families + opponents)
× distinct openings × (1 + reproduction frequency) / estimated effort.
No reruns give no reproduction bonus. Effort assumes one
unit for a targeted command or retreat check, two for positioning or focus
fire and three for a wider forecast experiment. This heuristic orders
research questions only. Never sum overlapping groups or infer strength.

## T20 cross-check

The original screen yielded eleven new losses, eight former draws and
three former wins. Ten ended in command capture. Retreat punishment exposed
all three former wins. Worker Screen Zerg first changed orders on turn
three against that specialist. Investigate Worker Screen (−31.25 points),
Medic Hold (−18.75) and Baneling Flank (−6.25). Resolved score moved from
29/62 to 28.5/60 while turn limits rose from two to four. T20's frozen
screening measure fell from 29/64 to 28.5/64. Keep the original decision.
