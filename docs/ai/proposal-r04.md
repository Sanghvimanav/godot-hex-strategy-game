# R04 · Does the proposal slot affect submitted orders?

[Tracker #225](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/225) ·
[P1 #245](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/245) ·
[Slot comparison #253](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/253)

After [setup and import](checks.md), use a clean revision with CPU PyTorch and run
`GODOT=godot python3 -m unittest ml.tests.test_proposal_r04 -v` from the repository root.
The test uses a temporary directory. The synthetic plan stays planned and carries no measurements.

`proposal_r04.r04_plan()` freezes the synthetic fits, exposed one-turn swap and five
diagnostic pairs. `rehearse_r04(record, godot, folder, corpus)` accepts the same
synthetic corpus as R03. Use a fresh temporary folder outside the repository.
Keep returned paths, replays and checkpoints local.

For each model the denominator is two Arena decisions, one per faction.
The disabled search uses the enabled observation, completed stage and deadline poll.
Simulation totals may differ and are recorded for each search. Compare joint orders
by unit. A proposal can match an existing candidate without replacing a plan.
Selection includes those matches. Direct changes submit the proposal, indirect
changes submit another plan and unchanged submissions include coincidental matches.
Pruning means the planner cut short the proposed plan's reply evaluations.

Each diagnostic compares enabled and disabled Terran orders against the same legal
Zerg rest reply. Only completed one-turn outcomes support a gain, loss or tie.
Record unfinished comparisons separately. A change in proposal score across a
pair can leave submitted orders fixed. Inspect proposal actions and the disabled
submission before attributing an effect.

One-turn caps carry no full-game score. Strength, uncertainty, deadline eligibility
and dashboard publication require separate activation and a new linked record.

For a local preview, create a temporary directory with
`Controller.new_simulation(folder)`, run the rehearsal in that folder and
call `Dashboard(root=folder).slot_preview(record, rehearsal)`. The preview
checks the planned record, checkpoint and each private swap replay digest.
Only the digests appear alongside the comparison. It leaves the controller
journal and measured leaderboard unchanged.
