# Supervised pilot #140 · 25 December 2026 Pacific

**Leave the campaign inactive.** Both smoke comparisons were inconclusive.
Neither changed any paired orders. Terran positioning remains a candidate for
diagnosis. The pilot established local recovery and evidence retention. It
did not measure improvement against Balanced, independent opponents or humans.

## Freeze and dispatch

All five attempts used Godot 4.6 on one local Mac worker on AC, at rules,
control and trial revision `67cde3afd7fc47f630cf4d7b6538297097784efa`.
Only the Challenger profile flag varied. Both seats used handwritten search,
two own plans, four replies, fixed work and a 5,000 ms observed decision
target. The opponent and baseline are the same unflagged policy. No league
weight, promotion or live default applies to this self-comparison.

The [plan builder](../../hex-strategy-game/tools/research_pilot.py) selects
the first eight registered arena-v4-other-public-openings, the next eight
for the follow-up and the seventeenth for a separate interruption drill.
Each smoke arm covers all eight families once with both faction assignments.
A preliminary 2×2 preview was superseded before any launch because reply
diversity requires four replies. Corrected no-game previews launched zero
games. The first plans estimated 90 seconds for the drill and 720 per arm
using the controller example's conservative 45 seconds/game. The linked
follow-up used 4 seconds/game after observing 87 seconds for 32 seats.

Both arms of each comparison were queued before either played. One attempt
per arm, no retries, fixed stops at 16 games or 720 seconds. The drill
allowed two launches or 120 seconds. A roster check before dispatch, shared
admission and immutable attempt IDs limited this pilot across restarts to
66 launches, 3,000 seconds and USD 0 within the 500-game and 3,600-second
authorization. No sealed, training, human or external compute inputs.

## Measured comparisons

| Matched opening set | Arm | W / D / L | Score | Terran | Zerg | Decision p95 | Seconds |
|---|---|---|---|---|---|---|---|
| First | Unflagged | 7 / 2 / 7 | 50% | 31.25% | 68.75% | 26.517 ms | 44 |
| First | Distinct threats | 7 / 2 / 7 | 50% | 31.25% | 68.75% | 26.220 ms | 43 |
| Second | Unflagged | 8 / 0 / 8 | 50% | 12.5% | 87.5% | 30.176 ms | 44 |
| Second | Joint edits | 8 / 0 / 8 | 50% | 12.5% | 87.5% | 30.969 ms | 43 |

Wins score 1, draws ½ and losses 0. All 64 games resolved, so counting caps
as losses leaves scores unchanged. Each comparison had zero matched gain,
zero observed standard error across eight opening means, zero new losses
and zero faction or family declines. Eight identical paired outcomes cannot
establish equivalence. A gain required at least two points and more than
1.96 standard errors with no safety blocks. Independent replay review found
no changed joint orders, recorded conduct flags or target misses. The
0.793 ms p95 increase with joint edits was small relative to the target.
Both arms conceded six command captures on set one and three on set two.

The first hypothesis tested whether diverse replies could help after T20's
retreat-punishment weakness. Its decision digest
`0087d45860c7b2c46e9508e22f9b89ed4e7b33fdb8a50c2bd28b1422b4a184e7`
is the predecessor of the second trial, which tested own-plan coordination
on different development openings. Both decisions were inconclusive and
remain Experimental. The second decision was recorded after the failed drill
settlement while the controller was stopped. Its operational block was
`stopped`, so it issued no follow-up recommendation. Next, inspect
whether eligible replacement slots were available and whether edited plans
were selected. The replays establish submitted orders only. The two sets
are different, so their Terran score difference cannot be attributed to a flag.

**Separate historical negative.** The [T20 reader](research-iteration.md)
reverified the original eight local runs in a separate journal with no new
games. Selective depth scored 28.5 versus 29 points in 64 seats counting
caps as losses, with four versus two unresolved. Resolved-only scores were
47.50% versus 46.77%. This preserved negative uses T20's original rule,
unequal continuation work and inspected cases. Its eleven new losses remain
historical review items. No historical game enters the pilot score or usage.

## Interruption and checks

The supervisor exited after a deliberate emergency stop during the second
drill launch. A new controller rebuilt its index and remained stopped.
The failed attempt retained the first Terran receipt on seed 152162.
The matching Zerg ID remained pending, charged and ineligible for retry.
Neither seat contributed to the comparison. Reconciliation with a verified
absent worker and the same receipt twice did not duplicate it.

Previously even a settled no-retry failure blocked all future admission.
The [recovery repair](research-recovery.md) requires an explicit review of
the entire missing list after failed settlement and verified absence.
On this journal, an explicit resume for checks still returned
`reconciliation_required`. After acknowledgment, an unrelated admission
check passed, the original attempt returned `duplicate_attempt`, and the
controller was stopped and rebuilt again. These checks launched no work.

The [audit index](pilot140/audit.json) covers 66 charged launches, 65
distinct verified receipt digests, four exact manifest files and no open
reservations. Game IDs are scoped by attempt. Paired arms intentionally
share opening and faction keys. The ledger charged 201 aggregate seconds
including 27 for the drill and zero incremental USD, all on one Pacific day.
The four completed arms averaged 22.1 scored games per compute minute
including imports, or 19.1 including the interruption. These small search
limits cannot predict production throughput.

**Synthetic checks only.** A separate simulation exhausted 10,000 fixture
game slots, rejected another reservation after reopening with `daily_games`,
expired at seven elapsed days and remained stopped at day eight. Another
simulation paused automatically on unsafe storage and retained zero usage.
No synthetic observations enter the measured records. No schedule was enabled.

## Verification and owner decision

Run from the repository root. The tests check the archived manifest bytes
and receipt coverage. The audit checks the drill sequence from the first
receipt through the second launch, emergency stop, failed settlement,
second decision, verified absence, resume, acknowledgment of the missing
Zerg game and final stop. For the private audit, copy the stopped archive's
queue outside Git. Keep the temporary copy private and never resume it.

```sh
python3 -m unittest ml.tests.test_research_pilot ml.tests.test_research_resources ml.tests.test_research_recovery ml.tests.test_research_schedule
umask 077
copy=$(mktemp -d)
cp -R "$(git rev-parse --git-common-dir)/arena-evidence/v1.4a/pilot140/queue" "$copy/queue"
python3 hex-strategy-game/tools/research_pilot.py "$copy/queue" > "$copy/audit.json"
diff docs/ai/pilot140/audit.json "$copy/audit.json"
```

Keep completed traces protected with the private journal and plans. The four
versioned diagnostic records in this directory's pilot140 subdirectory omit
orders. To roll back, keep the queue stopped, preserve its archive, remove
the isolated pilot tooling and use a fresh compatible journal for any future
authorization. Older readers may reject the acknowledgment event. Do not
rewrite history. No gameplay rollback is necessary.

Before any separate owner approval, require full regression and independent
specification and implementation reviews. Production clock, worker inventory,
wake checks, delivery and expiry enforcement still need integration as in the
[schedule design](research-schedule.md). Use at most six aggregate compute
hours and 10,000 games per Pacific day, two concurrent experiments, one worker
during active use, 60 minutes per experiment and USD 0. Stop on battery,
unsafe accounting, storage or repeated infrastructure failures. Review every
30 minutes and on completion, reconcile nightly and report at 08:00 Pacific.
At seven days stop without extension and review strength, losses, costs,
reliability, unresolved weaknesses and evidence gaps before another decision.
