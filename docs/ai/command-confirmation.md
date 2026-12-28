# Command follow-up for Sentinel

**Completed.** The [Command results](command-results.md) show a 6–6 split
and a blocked gate. The one-use authorization is consumed. The procedure
below records the completed run and grants no authority to repeat it.

The [elimination comparison](sealed-results.md) ended with 12 caps. Its
authorization is consumed. This separate one-use comparison measures
Sentinel against Balanced with [Command objectives](economy-command.md) on unfamiliar economy
boards. Do not pool the results. Six mirrored openings give one pair per
layout and starting-store combination. That leaves substantial uncertainty
and no replication within a cell. The 60-turn limit and the
[statistical and safety requirements](full-game-gate.md) still apply.

## Preparation

Use the original evaluator-controlled private directory as `ROOT`.
Never initialize, copy, reset or rotate it. Keep all paths, digests, raw
results, registry entries, approvals and logs private. Use the reviewed
clean checkout, Godot 4.6 stable on PATH after import, Python 3.11, AC
power and the same supervised-local admission ledger. Reconcile earlier
work first. The public CLI checks use only temporary synthetic custody.

```sh
python3.11 -B -m unittest -v ml.tests.test_command_cli ml.tests.test_command_gate
```

Before drawing, obtain independent review of the rules, sample, screen,
code equivalence, prior settlement and complete exposure inventory.
The CLI requires the original registry, archive, settled report and
consumed claim, pool and seed entries. It carries forward registered
datasets including retirements and excludes historical and public
reservations. It compares economy unit and deposit geometry under all
rotations and reflections, ignoring labels, stores and Command locations.
Check other generators and unregistered exposures independently. Stop
if the inventory is incomplete or the previous archive changed.

Only with authorization for this sample, run the following **once**.

```sh
umask 077
tool=hex-strategy-game/tools/sealed_confirmation.py
python3.11 -B "$tool" freeze "$ROOT" --command --openings 6 --seconds 3600
```

Preserve `$ROOT/economy_command_v1` even if interrupted. It contains the
new plan and extended registry. Leave the original files untouched. No
substitution, extension or retry is allowed.

## New approval and measurement

Use the [independent screen and owner input formats](sealed-confirmation.md#external-inputs)
in `$ROOT/economy_command_v1/screen.json` and
`$ROOT/economy_command_v1/owner.json`. Require a fresh signed review of
the execution revision against the measured source, including the known
specialist and faction risks. Require owner approval of that exact screen,
a unique claim ID, the new frozen digest, version `full-game-v3` and this
exact suite.

```json
{"benchmark": "decisive_full_game", "arena_suite_version": 2, "map_profile": "economy_command_v1"}
```

Preflight does not reserve or play. Only proceed on a ready result and
explicit authorization for the reviewed conditions.

```sh
python3.11 -B "$tool" preflight "$ROOT" --command
```

The single supervised attempt uses `exp-sentinel-command-127`, at most
12 games, 3,600 seconds including verification and USD 0 incremental.
The runner charges interrupted pairs in full and consumes the new claim
in the original `consumed.sqlite` before play. Stop on failure and
preserve partial evidence for reconciliation.

```sh
python3.11 -B "$tool" run "$ROOT" --command
```

Read the result separately. Without `--command`, report reads the old comparison.

```sh
python3.11 -B "$tool" report "$ROOT" --command
```

Follow the [independent assessment procedure](sealed-confirmation.md#independent-assessment)
in the new conditions digest directory immediately under `ROOT`. Verify
both seats, Command and elimination outcomes, caps, replay, timing and
all independent findings. Only after a matching settlement and audit run

```sh
python3.11 -B "$tool" assess "$ROOT" --command
```

Missing evidence keeps the gate blocked. Balanced remains champion pending
a separate human decision.
