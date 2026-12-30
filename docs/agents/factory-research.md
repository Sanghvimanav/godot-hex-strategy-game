# Research task for approved development comparisons

The Mac orchestrator checks hourly at quarter past. It starts paused.
Use the [shared factory protocol](factory.md) and the same Mac and private
controller journal as the other tasks. GitHub Issues carries the plan,
dependencies, outcome and follow-ups. The controller owns the measurements.

## Plan before activation

For each supported proposal, to-spec specifies the hypothesis, observation,
frozen control and Challenger, public development pool, equal work limits,
failure and success criteria, uncertainty, latency, budget and stop rules.
Use to-tickets to link one experiment ticket per comparison. Reuse existing
tickets. Attach the proposed machine-readable entry to the marked planning
comment, never a command sourced from GitHub. Do not publish private inputs.

An entry has kind experiment, number, scope and comparison. The latter is a
two-element list of complete [controller plans](../ai/research-controller.md),
control first, then trial. The trial has an iteration object whose control
equals the first experiment ID. Use new IDs and pin exact available commits.
The [pilot builder](../../hex-strategy-game/tools/research_pilot.py) illustrates
the schema only. Never reuse pilot authorizations. Both arms use registered
development openings, identical rules, 5-second work targets, one worker,
USD 0, a single final stop and no retry. Include both arms in the budget.
Use only the existing matched handwritten Arena adapter. Do not route
training, neural checkpoints, fresh validation, sealed or human games here.
Record unsupported objectives as proposals requiring a separate adapter.

Validate the proposed JSON object with milestone_ticket and entry via stdin.
Finalize the experiment ticket before drafting. The draft command checks
controller history and policy, reads the ticket from GitHub and returns a
copy of the proposed entry with `ticket_sha256`. This digest covers the
project, issue number, exact title and body, including whitespace. Draft
writes nothing to GitHub or the controller. Use the returned `entry` in the
planning comment and owner-reviewed main configuration. Use the matching
`binding` for the private permit. Preview reads the first eligible live ticket.
Neither command
guarantees capacity, executable availability, private permission or success.

```sh
python3.11 -B scripts/factory_research.py draft < proposal.json
python3.11 -B scripts/factory_research.py preview
```

## Activation boundary

Use the owner-approved main configuration, ready ticket with completed
dependencies, open parent, and a separate owner-issued private permit.
The permit is factory-approval.json with mode 0600 in the existing controller
root. Its scope must equal factory-development. expires_at is an ISO timestamp
with offset. bindings maps decimal ticket strings to the exact digest from
draft. The digest covers project, parent and entire entry. Recheck preview
against the approved digest. Regenerating a plan changes its digest.

A missing digest or changed ticket stops admission. The bridge checks ticket
identity again at delivery and after closure. The receipt identifies the
entire approved entry. A changed closed ticket or old receipt leaves an
evidence gap. Stop for owner review. A revised comparison needs a new draft,
unused experiment IDs and fresh approvals. GitHub reads and writes are
separate, so an edit can race a comment or closure. Reconcile any such
partial delivery before continuing.

Only the owner can enable the task and approve a running controller.
No task creates a root, grants permission, starts or resumes the controller.
Pause or stop the controller for immediate interruption. Disabling the task
or revoking a permit blocks further dispatch, without interrupting an arm
already in flight. Reconcile partial work before further execution.

## Execution and evaluation

Hold the shared factory lock through run, private review and finish. Follow
the ticket protocol. Verify that the first eligible ticket, approved protocol
and scope agree. If the owner has requested a stop, end. Use the trusted Mac
checkout, the installed Godot 4.6 executable and Python 3.11.

```sh
python3.11 -B scripts/factory_research.py run
```

The bridge queues both plans before any games. Each queue event records the
digest of the approved entry, including its ticket digest. Resume, finish
and delivery checks reject unbound or mismatched events, even when another
approved draft names identical plans. Leave older events intact and use
fresh IDs for a revised comparison. The bridge rechecks GitHub and the
private authorization before each arm and delegates all reservations,
settlement, replay and verification to the controller. Prior completed arms
are reused. An interrupted or failed attempt stops further measurement.
A delivered result ends the run.

On review, inspect the returned aggregate and every new loss locally. Compare
both replays with the controller's replay command and the reported control
and trial IDs. Inspect latency, faction and family declines, legality and
tactical failures. Avoid unsupported causal claims. Send the following JSON
fields via stdin to `python3.11 -B scripts/factory_research.py finish`.

- trial is the exact trial experiment ID.
- replays maps every new trial loss game ID to its private review.
- findings is a list of experiment_id, game_id and finding objects for
  critical_tactical_failure or material_latency_regression.
- tradeoffs records the evidence and limitations. regression_review is
  Passed or Failed. Stop on insufficient evidence. Never fabricate a pass.

The controller computes the paired verdict. The bridge publishes the
approved question, criteria, counts, faction breakdown, cap sensitivity,
uncertainty, costs, evidence references and next decision. Only a verified
receipt permits ticket closure. Closure means evaluation finished, including
negative or inconclusive outcomes. The planner rechecks the exact receipt
against local evidence. Development results cannot trigger a creator test
or change defaults. Follow-up work goes through planning and new tickets.

On a failed or interrupted attempt, leave one safe blocker comment on the
source ticket with marker `<!-- hex-research-blocked:TICKET:BINDING -->`
and apply ready-for-human, using fresh admission and duplicate checks.
Never post raw errors or private notes. On transient access, insufficient
permission or delivery errors, report locally and end. A subsequent run
can deliver an existing decision without another measurement.
