# Phase 2.5 · Factory readiness

## Problem and decision

The first rehearsal advanced past a closed engineering ticket without evidence,
ignored open retro work, and accepted an edited experiment. The Mac needed
manual setup and the last merge decision depended on prompt compliance.
A comparison between handwritten policies cannot establish iterative learning.

As the owner, I need the factory to stop at missing evidence and show which
decision is needed. As the reviewer, I need the exact revision and checks to
remain current. As the planner, I need a reproducible cost and lineage record
after interruptions. Use the existing six roles in a supervised bootstrap.
The approved implementation scope below is separate from activation on main.

## Work tickets and acceptance

| Ticket | Depends on | Observable acceptance |
| --- | --- | --- |
| R · Mac runner | — | Doctor and tests select one durable environment, Apple Git and Godot by name. Concurrent checks stop safely. Exercise the default and optional suites serially. |
| G · Review and delivery | — | The final merge command checks both reviews, CI origin, current scope, head and base, objections and threads. Stale or failed reviews cannot merge. Require merged delivery or a documented owner exception. Pending approved retro work holds planning. |
| D · Experiment identity | — | Bind the approved experiment to GitHub number, title and body. A changed request stops admission and invalidates completion evidence. |
| L · Learning rehearsal | — | Fit two generations from synthetic decisions and outcomes. Check held-out pairs, lineage, controller accounting, durable restart and the creator-test hold. Reject corrupted state and keep all artifacts local. |
| E · Full rehearsal | R, G, D, L | Reproduce planning, build, failure, bounded rework, independent review, local merge, research, delivery, retro and next planning. Exercise owner holds. Separate simulated outcomes from live checks. |

Test through the public commands and admission decisions because all six
triggers depend on these handoffs. Use a local Git remote and disposable
journals. Never use the shared campaign for a rehearsal. A green rehearsal
demonstrates control flow only. An unfamiliar opening paired by faction is
the unit of assessment. Lower training error alone cannot justify promotion.

## Exit and rollback

Keep GitHub main unprotected. The factory checks apply only to its own
merge path. A direct push or another actor can bypass them and main can
move between the last read and a head-bound merge. Leave automation paused
on any uncertain result. Revert the factory branch changes through review
if needed. Keep private training data, weights and playtest notes local.

The owner retains the Phase 2 stack (#284, #290, #291) and prerequisite
#264. The runner must also cover the executable lookup behind #282.
The learning fixture grants no authority to run #266, #267 or #268.
Those tickets still need a reviewed real adapter, frozen parent, disjoint
training and unfamiliar assessment pools, limits, stopping rules, tactical
and latency checks, private permission and independent activation.
No real training, playtest, release, spending or default changes here.

## Reproduce locally

Track R and E on #296, G and D on #297 and L on #298. Run these checks
from the trusted checkout. They use fixtures with no GitHub writes.
The last command exercises both the normal path and refusal paths.

```sh
export PATH=/usr/bin:$PATH
python3.11 -B -m unittest discover -s scripts -v
python3.11 -B scripts/rehearse.py
```

Also run the [Mac checks](factory.md#mac-runner) in a clean linked worktree,
including integration separately. Keep the [learning fixture](factory-learning.md)
apart from the [comparison bridge](factory-research.md). A live scheduled
task, GitHub merge and human games are outside this rehearsal.
