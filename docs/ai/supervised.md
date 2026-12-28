# Supervised development comparisons

One command previews tracks, race and survival. No campaign, scheduler, retries,
secrets, spend or measured evidence are enabled by this change. A plan or
digest alone grants no permission. Leave the controller and check-ins paused.

## Preview

Save this synthetic historical example outside Git. The full control and
Challenger SHAs identify the source of each arm. The checkout SHA identifies
the separate runner. Use the original record timestamp to reproduce a plan.

```json
{
  "schema": 1,
  "kind": "survival",
  "control": "c80142c20744c379588636a64108fd9df9e8cc55",
  "challenger": "2eaeb7e8df12fe02e5636a0d4f14be843a5d18aa",
  "checkout": "cccccccccccccccccccccccccccccccccccccccc",
  "created_at": "2026-12-26T00:00:00+00:00"
}
```

```sh
scripts/ai supervised "$plan" --root "$root"
scripts/ai supervised "$plan" --root "$root" --report
```

The default read-only JSON preview works without a queue, Git ancestry or
Godot. Inspect the resolved plans, budgets, expected game IDs, verified counts,
outcomes, charges and remaining work. During a run, repeat this same command.
Use `--report` for a read-only exit check. It exits nonzero for an incomplete
roster. Completion measures receipt coverage and settlement. Strength,
changed decisions, statistical thresholds and advancement require separate
review of the declared criteria. There is no promotion or qualification verdict.

## Plan versions

Schema 1 is read-only. It preserves the plan builders from 2eaeb7e and keeps
the old paths intact. Use the same SHA twice for tracks, which varies flags
within one build. Race and survival need distinct SHAs. Each original arm
uses the control build for both seats. Revised and diagnostic arms use the
Challenger build for both seats. Only the depth policy and tests may differ
under the game project. For schema 2 the control SHA identifies the shared
rules and opponent revision, including Balanced. The code revision records the
actual build for each arm. Schema 1 retains the historical per-build identities.
No branch names, parent lookup or policy fallback.

| Kind | Historical diagnostic | Historical comparison | Total games | Schema 2 comparison |
| --- | --- | --- | ---: | --- |
| tracks | 710013–14, four profiles | 710048–55 | 80 | 710104–111 |
| race | 710013–14 | 710056–71 | 196 | 710088–103 |
| survival | six protected seeds | 710072–87 | 204 | 710112–127 |

Schema 2 gives every diagnostic the [six exposed openings](mirrored-report.md)
in both seats and uses separate development ranges from the historical public
catalog. Tracks compares cached, depth, scoring and both against Balanced.
Race and survival compare both builds against Balanced and four frozen
tactical opponents. Only Balanced gets the entire 16-opening block. Each
other opponent gets its first eight. Every plan uses 4×4 work and 5000 ms
per seat. Cached decisions on both seats require a positive elapsed time
and 1–16 simulations. Inspect the exact flags and aggregate limits in the preview.
The first admitted step freezes all plans with new IDs in the shared journal.
After successful settlement the controller links a validated, diagnostic-only
Experiment record to the settling attempt. Each arm reports its `record_sha256`.
The record includes all verified receipts with source attempts and all charges,
including earlier failed launches. Preview rechecks the record against the
frozen plan, paired receipts and journal. Missing or altered evidence blocks
progression.

## Operator procedure for separately authorized work

Use a trusted clean runner checkout and trusted local policy commits containing
the Vanguard development adapter. This branch does not ship the gameplay
policies. Set GODOT to a trusted absolute Godot 4.6 executable. Use the
existing private [controller root](research-controller.md) outside Git.
A supervised step requires a paused, previously running local controller.
A stop, scheduled queue or simulation blocks dispatch. Admission samples
current machine conditions and shared capacity. No historical power override
or campaign authorization is imported.

Place the reviewed [mirrored history](mirrored-report.md) at
`$root/mirrored-history.json`. Preserve the original history and its evidence.
Preview works without history. First admission requires reviewed history with
matching comparison conditions. The controller freezes that history in the
first queue event. Later previews replay completed diagnostic arms in roster
order against that snapshot, retaining each seat's best verified outcome.
Publishing results to the external history file cannot invalidate an earlier
arm or lower the frozen baseline. The comparison recomputes each current row
from the hashed manifest and trace against the exact frozen plan. An incompatible
opening, an opposite-seat downgrade, failed exposed targets or a cap blocks
widening.

After owner review of the exact plan, root, journal, history and next arm,
supply `--step EXPERIMENT_ID --approve SCOPE` to the preview command for one
step only. Verify that authorization is still current. Never pipe preview
values directly into dispatch. The CLI checks the pinned checkout, snapshots
tracked game inputs, runs Godot with temporary user directories, verifies
each result, charges launches and restores pause or preserves a stop.
A script error, failed exit, invalid receipt, interrupted import or incomplete
step returns nonzero. An abrupt controller death may leave an open reservation.
Reconcile it before any further action.

If settlement succeeded but the record link is missing, preview marks the arm
incomplete with `needs_finalization` and blocks the next step. Use the original
roster arm ID from preview, including when a replacement settled the arm.

```sh
scripts/ai supervised "$plan" --root "$root" --finalize EXPERIMENT_ID
```

This local action rechecks paired receipts and settlement, writes or verifies
the exact record and links it once. It never dispatches games, changes charges
or changes controller mode. A conflicting file requires manual evidence review.
If a crash preceded the automatic pause, restore pause before the next step.

Use the [recovery procedure](research-recovery.md) after interruption.
The preview already includes the recovery inventory. Only after confirming
absence, settling and acknowledging the failure, add `--workers-absent` to
the preview. A linked step additionally requires `--workers-absent` and
`--replacement APPROVAL_SHA256` with separate owner approval for those
exact missing IDs. Earlier receipts and charges remain attributed to the
original attempts.

Run `python3.11 -m unittest ml.tests.test_supervised` for isolated synthetic
CLI tests. No historical checkout or private data is required.
