# Local research decisions

## Event contract

Read Controller.status()["events"] in order and select action "iteration".
An empty list is normal before the first review. Rebuild preserves all events.
Each reviewed trial has at most one immutable event, with the following fields.

* action "iteration", experiment_id (trial), attempt_id, at (ISO UTC), reason (string)
* decision object containing direction (string), stage (smoke, development,
  screening or validation), outcome (gain, negative, inconclusive or rejected),
  maturity (Experimental, Promising, Validated or Promotion-ready),
  blocks (list of strings), next_action (string), owner_review (boolean)
  and evidence (list of compact manifest references).

A decision never implies dispatch, eligibility or authorization. Keep the
journal private. Summary consumers may ignore additional fields.

## Reproduce a measured decision without playing

With the original local [T20 screen](t20.md), use a fresh private root.

```sh
root=$(mktemp -d)
tool=hex-strategy-game/tools/research_controller.py
export T20_SCREEN="$(git rev-parse --git-common-dir)/arena-evidence/v1.4/screen"
python3 -c 'import json,os; print(json.dumps(dict(t20_screen=os.environ["T20_SCREEN"])))' > "$root/review.json"
python3 "$tool" --root "$root" iterate "$root/review.json"
python3 -m unittest ml.tests.test_research_iteration
```

The [matched reader](weakness-report.md) verifies the eight original plans,
records, manifests and traces against committed digests. T20 counted unresolved
games as losses. Its 28.5 versus 29 points in 64 seats yield a negative
result. Different continuation budgets and inspected openings preclude
advancement. Review all eleven new losses before using the highest-ranked
diagnostic question. Only the manifest IDs and digests, compact findings and
replay references persist. The synthetic aggregate ID exp-t20-screen is
reserved. Repeating an identical review returns the original decision even
after retention removes the traces. Its capacity estimate is historical.

## Freeze a comparison

Prepare two [controller plans](research-controller.md) before either arm runs.
Queue the baseline first with the control revision as its code revision. Use a
different ID for the trial. Freeze the same opponent, start list, rules,
execution, search limits, budget and checkpoints. No retries. Use one seed
per pair, both seats, a 5,000 ms decision budget and one final stop for
supervised execution. Use metric `match_score` on the trial and include a
top-level object such as

```json
{
  "iteration": {
    "control": "exp-defense-baseline",
    "direction": "command_defense",
    "approach": "early_retreat",
    "activity": "weakness",
    "stage": "smoke",
    "target_pp": 2
  }
}
```

Dry-run checks individual inputs. Queue checks the predecessor, control and
other plans under lock. Start a direction with smoke. For each subsequent
trial include the latest decision's `link` as `iteration.predecessor`.
Keep direction and approach IDs stable across revisions. A repeat of a
negative or rejected approach or hypothesis also requires `new_evidence`
pointing to a later decision with distinct evidence in the same direction.
After three consecutive unsuccessful trials include a written `reassessment`.
After five change the approach. Ten pauses that direction alone.

Use 16–32 smoke, 64–128 development, 256–512 screening or 1,000–2,000
validation games **per arm**. Advance the same winning candidate and criteria
one stage at a time. The proposed minimum per arm must fit both daily
budgets including the control. Calibrate seconds per game again before
queueing. The recommendation reserves nothing and never bypasses resource
admission, pause, stop or recovery. Flexible activity suggestions use
today's trial games and reservations against targets of 40% weakness, 20%
exploration, 20% validation, 10% exploit and 10% regression.

The supervised runner supports only public development sets of at most 29
openings per plan, sufficient here for smoke. Later stages require an
independent trusted report/replay provider. Their tests use synthetic runs.
A local plan may declare additional nonsealed cases. Pool checks cover the
built-in catalog and declared identities. They cannot certify external
provenance. Verify the complete registry independently before any measurement.
Never enter sealed, human or training data. Validation rejects previously
queued openings, freezes the screened winner and retires every reviewed case
to development, including unsuccessful results.

## Interpret a decision

After both arms settle, inspect the matched report and use the same
`iterate` command with a private review like this one for a trial with no
new losses.

```json
{
  "trial": "exp-defense-trial",
  "findings": [],
  "replays": {},
  "tradeoffs": "No material declines in the inspected matchups.",
  "regression_review": "Passed"
}
```

Use the matched reader's findings format. Include a short diagnosis keyed by
each newly lost trial game ID in replays. Mark regression_review Passed or
Failed based on independent regression checks. Keep notes free of private
orders and traces. Conduct violations invalidate the comparison. Critical
findings, missed budgets and failed checks reject advancement. Faction or
family declines over five points require investigation. Document smaller
trade-offs too.

Score resolved wins, draws and losses as 1, ½ and 0. Report unresolved
counts and caps-as-losses sensitivity. Average matched seat deltas per
opening. The descriptive standard error in points uses the sample deviation
of those means divided by the square root of the opening count. A gain
requires complete resolution, at least two openings, a delta above 1.96
standard errors and the declared target. This screening heuristic cannot
establish statistical confirmation. A smaller target than two points needs
an explicit exception. Use targeted with positive integer min_captures_prevented
(fewer command captures conceded), or efficiency with positive integer
min_savings_ms (lower decision p95). Both require measured improvement.

Prioritize gains of five points. Ten or more requires independent openings
at the next stage, including a second validation if necessary. Development
gains become Promising. Independent gains with regression clearance become
Validated and produce a local consolidated PR draft for owner review.
Promotion-ready stays unavailable here. Only the independent
[full-game gate](full-game-gate.md) can establish eligibility. No command
opens a PR, promotes a candidate, changes playable settings or launches work.

## Closing a failed comparison

After a failed or stopped execution settles, pass
`{"trial":"exp-defense-trial","finalize_failed":true}` to `iterate`.
At least one arm must have a failed accounting receipt and neither may have
an open reservation. This records an inconclusive result and closes both
arms, including an unplayed opponent. The link allows a new smoke plan.
It cannot justify advancement or satisfy a new measured evidence requirement.
Worker reconciliation remains mandatory for outstanding receipts.
