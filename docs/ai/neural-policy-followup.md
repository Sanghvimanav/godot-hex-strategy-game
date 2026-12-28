# Private Neural Policy Follow-up

This manual workflow defaults to a dry run. No training or calibration is
authorized by #167. Keep Arena evaluation separate. This workflow accepts
no Arena runs, prior continuation files or Actions artifacts. Legacy ranked
commands without verified sources now fail, including the historical
Rejected Continuation Labels trainer.

## Prepare one attempt

Restrict the private-training environment and runner group to reviewed
workflows on protected main. Require environment approval. Provision one
isolated, ephemeral Linux x64 runner with the ephemeral label, Git, Godot
4.6 and CPU PyTorch on Python 3.11 (both python3 and python3.11). Disable
runner debug logging and external log collectors. Never share this runner
with PRs or other jobs.

Before releasing the job, have the evaluator stage the following regular
files in a fresh runner-owned mode 0700 tmpfs at `/run/private-training`
outside the checkout. Use private copies only.

* `plan.json` follows the [training export contract](training-export.md).
  Bind the revision and rules to the dispatched commit. Include the complete
  parent chain, approved registry and training source IDs.
* `checkpoint.pt` must match the frozen checkpoint and first ancestor digest.
* `seed-base` contains a positive decimal integer up to 2147475728. Reserve
  both this seed and the seed plus 7919 in the new training pool before
  dispatch. Each seed runs both neural seats in one shard. Only the movable
  smoke preset and Balanced profile are used.

Choose `dry-run` to check both openings together without starting a game.
Only after separate authorization for a measured run, choose `ranked` and
the approved epoch count. The evaluator must additionally provision
`ranked-approval` containing the exact string
`<run ID>:<run attempt>:<commit SHA>:<epochs>` for that attempt. Never
provision this file for a dry run. The workflow cannot authenticate the
evaluator's private declarations. Use a trusted, immutable input source.

Before any ranked dispatch, obtain explicit owner approval for immediate
raw cleanup and provision the separate durable assessment mount using the
[private assessment procedure](training-export.md#private-assessment-and-cleanup).
Dry runs need no assessment mount. Only numeric held-out results reach
the job summary. Keep the private assessment after destroying the runner
and scratch tmpfs on every exit. Cleanup removes staged inputs, work files
and the resulting checkpoint. This workflow cannot promote a checkpoint.

## Verify the ranked inputs

Merge and trainer verification both require an imported Godot 4.6 checkout.
Set `GODOT` or put `godot` on PATH. Both stages use the suite to reconstruct
opening metadata, including rotation and variation, without playing games.

The exporter records order fingerprints alongside observation-only rows.
For each start, compare mirrored trajectories at their first differing
orders. Require identical parent observations, a shared opponent response,
distinct resulting observations and different terminal outcomes. This
compares observed continuations under different policies and cannot isolate
a causal effect of one action. At most two pairs qualify. If either family
has no usable sibling pair, stop. Never top up with evaluation examples.

Merge validates all four games, the original value digests, seats, families,
receipts and checkpoint ancestry. The trainer reproduces both files and
the manifest from those private shards before splitting by family. It
requires a pair in both splits. The source of trust is the isolated
exporter and its original shards. Digests cannot prove authenticity if an
attacker controls that workspace.

For synthetic verification from an imported checkout with CPU PyTorch,
run the following commands. No games or training are needed.

```sh
GODOT="$(command -v godot)" python3.11 -m unittest -v ml.tests.test_training_export \
  -k neural -k pairs -k ranked -k merge_refuses -k checkpoint -k explicit_disjoint -k preflight_binds
```
