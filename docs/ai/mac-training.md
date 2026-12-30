# Local training diagnostics on a Mac

This is a manual command. A successful dry run or throughput calibration
does not authorize generation or training. The command never dispatches
a workflow, uploads data or promotes a model.

## Prepare and validate

Use an isolated clean checkout and the Python 3.11 CPU PyTorch environment
from [AI checks](checks.md). Run `scripts/ai doctor`, then import Godot 4.6
once from the repository root. Keep this checkout unchanged through the run.
Untracked Godot UID sidecars for tracked scripts are allowed after import.

```sh
export GODOT=/Applications/Godot.app/Contents/MacOS/Godot
"$GODOT" --headless --path hex-strategy-game --import
umask 077
PRIVATE="$HOME/.local/share/hex-strategy-training"
mkdir -p -m 700 "$PRIVATE"
```

Use a private, unsynced local disk outside every Git checkout. Provision
the evaluator-approved [handwritten plan](training-export.md#prepare-a-plan)
as `$PRIVATE/plan.json`, owner-only mode 0600. Use ordinary files without
links. Freeze HEAD for both revision fields, declare one local worker
in `record.frozen_conditions.execution.worker_count` and reserve the built-in
`diverse-variations` source. Use a fresh attempt name.

```sh
scripts/ai train-local value "$PRIVATE" --attempt value01 --seconds 3600 --epochs 60
```

The default runs the actual exporter preflight without games, then removes
temporary logs. Review the stages, limits and USD 0 incremental cost.
The value diagnostic defaults to 46 seeded diverse jobs in one shard.
For a smaller attempt, add `--max-games 14` to both commands. This selects
the first 14 seeded jobs in exporter order, three each for Hydra Crossfire
and Medic Hold, then two each for Scout Kite, Worker Screen, Baneling Flank
and Attrition. The game count is part of the approval. Both sizes must
finish within the deadline. Merge verifies receipts and applies the hosted
diverse quality thresholds, including at least four labeled families.
Validation export and CPU training share a 25% base-scenario family holdout
with seed 0. The handwritten evaluator scores its nonterminal rows.

## Check a ranked diagnostic

Use a separate private directory with the same permissions and checkout
requirements. Prepare a [neural plan](training-export.md#prepare-a-plan)
as `plan.json` with the full generator ancestry and a new self-play
source. Supply the approved generator as `checkpoint.pt` and a decimal
integer from 1 through 2147475728 in `seed-base`. All three files must be
owner-only mode 0600 with no links. Reserve both the seed and the seed
plus 7919 in that source. Keep all evaluation starts separate.

```sh
scripts/ai train-local ranked "$PRIVATE" --attempt ranked01 --seconds 3600 --epochs 30
```

Ranked diagnostics have a fixed size and reject `--max-games`. Keep the
virtual environment's `python3` alongside the selected interpreter. The
launcher checks that they point to the same executable and puts that
directory first on the child PATH for Godot's neural evaluator.

The dry run checks the checkpoint digest, ancestry and both registered
openings together through the Godot exporter. An approved attempt runs
four Balanced smoke games in two sequential shards, one per opening with
both neural seats. Merge and trainer preflight reconstruct openings in
Godot and verify [sibling pairs](neural-policy-followup.md#verify-the-ranked-inputs)
from the original shards. The 50% family split requires one usable pair
in each half. If either is missing, stop and keep the incomplete attempt.
Never add Arena examples. The CPU trainer starts fresh. The assessment
records the checkpoint as generator ancestry.

## Authorize one attempt and recover

Obtain separate owner approval for this exact training attempt and digest.
After approval only, repeat the identical command with
`--approve-training "$APPROVED_DIGEST"`. The digest binds the private path,
attempt name, all input bytes, revision, stages and limits. The command
uses read-only copies of those inputs for every stage. It records operator
confirmation and cannot independently authenticate the owner.
Allow 1–3600 seconds for the whole command, including sleep, and 1–60 epochs.
Only one measured invocation can run per Mac user. Connect AC power on
a Mac laptop. The launcher checks both the reported source and battery
hardware flags before and during work. Missing telemetry stops the attempt.

Use Ctrl-C to stop. Watch for a nonzero exit, timeout or power loss.
Keep the entire private attempt directory, including the approval, staged
inputs, logs, traces, examples, checkpoint, assessment and status where
available. Only `status.json` marked `complete` with `assessment.json` counts
as finished. After an abrupt system or launcher failure, verify no workers
remain before another attempt. Never reuse an attempt directory or retry
under an earlier approval. Review incomplete work with the owner.

Keep compact assessments and attempt history privately. Apply the
[30-day default](../experiments/agent-operations.md) to raw evidence and
intermediate files. A diagnostic checkpoint is ineligible for promotion or
reuse as a parent. Hosted mount and cleanup procedures remain separate.
