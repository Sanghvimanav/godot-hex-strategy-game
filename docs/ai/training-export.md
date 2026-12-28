# Training export contract v1

The local dry run costs USD 0 incremental. No new calibration or training
is authorized by this contract. Use synthetic fixtures for checks.
Keep plans, traces, examples and checkpoints private.

For local diagnostics, see [Mac training](mac-training.md).

## Prepare a plan

Pass one private JSON object per exporter with these fields.

| Field | Contents |
| --- | --- |
| `record` | Planned or active v1 Experiment record. Use a selection fixture in validation and declare every training source as `self_play_training` in `data_sources` and by ID in `pipeline.training_source_ids`. |
| `registry` | [Pool registry](evidence-pools.md) with dedicated development training reservations and the validation fixture. Use evaluator-approved reservations. Never copy sealed openings into training workspaces. |
| `source_id` | Current self-play source. Use built-in `diverse-variations` for handwritten or an independent registered training range for neural. |
| `ancestry` | Empty array for handwritten. For neural, ordered checkpoint chain from current file to root. Each node has lowercase SHA-256 `sha256`, `parent` digest or null at root, and nonempty `sources` of training IDs. |

The current checkpoint bytes must match the first digest and
`record.frozen_conditions.challenger.model_or_checkpoint`. The union of
ancestor source IDs must equal all declared training IDs except the new
source. Parent provenance and private pool completeness depend on the
evaluator's declarations. The exporter checks links and public reservations,
and cannot independently authenticate the history or detect omitted private
reservations. No human examples, retired games or diagnostic fixtures qualify.

## Dry runs from the repository root

Use [AI checks](checks.md) to import Godot first. Set `PYTHON` to Python 3.11.
Use absolute paths. For both records, set `frozen_conditions.code_revision` to
`git:<full HEAD SHA>` and `rules_version` to that SHA without the prefix.
Preflight checks both against the exporter checkout. Use a clean worktree
because this check identifies HEAD and cannot attest uncommitted changes.

```sh
hex-strategy-game/tools/run_self_play_dataset.sh --preset=diverse \
  --training-plan="$HANDWRITTEN_PLAN" --max-games=4 --dry-run

godot --headless --path hex-strategy-game res://tools/neural_policy_dataset.tscn -- \
  --preset=smoke --seed-base="$TRAINING_BASE" --profile=balanced \
  --training-plan="$NEURAL_PLAN" --checkpoint="$CHECKPOINT" --dry-run
```

The full diverse preset has 46 explicitly seeded jobs, excluding 12 unseeded
legacy starts. The first command limits the plan to four. Neural smoke generates
both seats at the supplied base and base plus 7919. The fixture uses 800000
and 807919 for four games. Reserve both before sharding. Frozen fast/full
presets ignore seed overrides and are rejected, as is the Arena default 1701.
Handwritten smoke is a CI diagnostic only. Its value rows go to
`diagnostic.jsonl` and its training file is empty.

The dry run launches no games. Its calibration limits describe the one-time
#156 measurement, capped at one local worker, four games or 600 aggregate
seconds, whichever came first. The measurement finished on `6f19c34` with
four jobs in 321.30 seconds. That authorization is exhausted.

For any separately approved calibration, use an external deadline across the entire run,
a fresh private `--out` directory and one shard. Count all attempted games,
failed and capped games separately, and usable labeled rows. Divide completed
games and usable rows by total elapsed hours, including failures. Record
actual incremental USD and elapsed time in the Experiment cycle. The exporter
does not enforce authorization or a wall-clock timeout.

## Consumer boundary

Both exporters write `examples.jsonl` and the SHA-256 of the exact bytes as
`manifest.json` → `value_sha256`. Self-play merge validates each digest and
requires each terminal value row to carry its manifest's exact receipt.
It computes a fresh digest after sorting. Each row retains schema v1 with
`source.training_export` carrying the contract version, plan digest,
Experiment ID, training IDs, code revision, rules and checkpoint chain. Input `state` is
the perspective's `GameplayAI.observe` projection, including sighting history
from the start even when exploration rows begin later. Use only observation
features for inference. Seeds, lineage, outcomes and private ReplayV1 traces
are metadata or supervision. Replay reconstruction checks the pre-turn
and final state hashes. The exporter checks the declared winner and each
perspective's label against the verified final state. Failed games and caps have no value labels.

For **value prediction**, `target_kind=terminal_value` uses +1 for a win,
−1 for a loss and 0 for a terminal draw, from each seat. For **plan proposal**,
a value label does not identify which move to propose. No proposal labels are
emitted here. Offline decision matrices contain privileged teacher data.
A separate proposal dataset needs legal candidates, observation-aligned
targets and training provenance before use.

Ranked training accepts only verified neural exports. The trainer reconstructs
the value rows and ranking pairs from the original private shards and requires
usable pairs in both family splits. The value-only trainer requires `--split-key source.base_scenario_id` with
a positive validation fraction for these rows. At least two labeled families
must survive. Keep all rotations, mirrored seats, policy repeats and sibling
examples in the same family. Mixing with legacy rows or smoke diagnostics
fails. Historical standalone value-only datasets retain their existing behavior.

## Manual Value Model Experiment

The [private value workflow](../../.github/workflows/value-model-experiment.yml)
is manual only. Do not dispatch for engineering checks. Obtain separate approval
for generation, training, resources and cost first. No runner is provisioned by this change.

1. Restrict the `private-training` runner group to the reviewed workflow path
   on `refs/heads/main` and protect the `private-training` environment with
   reviewers and main-only deployment. A label alone cannot enforce isolation.
   Use a fresh single-job Linux x64 runner labeled `self-hosted`, `linux`,
   `x64`, `ephemeral` with Git, Bash, Godot 4.6 and Python 3.11 with CPU
   PyTorch preinstalled. Disable debug logging and log forwarding of private files.
2. Before accepting the approved job, mount a fresh private tmpfs at
   `/run/private-training`, owned by the runner with mode 0700. Provision
   only the evaluator-approved handwritten `plan.json` (0600) there via the
   trusted runner provisioner. Bind it to the exact approved main SHA.
   Keep the original in private storage. Never use dispatch inputs for plans.
3. Select **Value Model Experiment (private)** on main with approved positive
   epochs and an evaluation suite. The dry run checks all starts before the
   four sequential diverse shards. Merge repeats preflight against the actual
   seeds and compares the approved receipt, row provenance and byte digests.
   The diverse quality gate retains its stricter four labeled game families.
   At least two families must supply value rows. The baseline scores only
   nonterminal validation rows from the same 25% family split (seed 0) as
   the trainer. Counterfactual candidates enter evaluation only.
4. Before dispatch, follow the [private assessment procedure](#private-assessment-and-cleanup).
   All stages run in one job. No inter-job transfer, Actions cache or artifact
   is needed. Only numeric aggregates reach the summary. This workflow cannot
   retain a promotion checkpoint or trigger the legacy ranked follow-up.

The separate [Neural Policy Follow-up](neural-policy-followup.md) defaults
to a dry run and requires a private checkpoint and dedicated training starts.
Ranked runs need separate approval for each attempt. Keep Arena results and
hard negatives out of training.

## Private assessment and cleanup

For each measured value or ranked attempt, obtain explicit owner approval
for immediate cleanup of raw traces, logs and intermediate checkpoints as
an exception to the [30-day default](../experiments/agent-operations.md).
Record approval privately with the attempt. Without that exception, or if
a reusable checkpoint or promotion evidence is needed, do not dispatch.

Have the trusted provisioner mount a fresh, durable private filesystem at
`/mnt/private-assessments`, runner-owned mode 0700, outside the checkout
and scratch volume. Use a dedicated mount supporting hard links and fsync.
Give the job access only to this attempt. Preflight checks mount isolation,
permissions and writes before generation. The provisioner must verify that
storage survives runner destruction. No storage credentials go to Actions.

Immediately after training, preserve the mode 0600 `assessment.json` on
that volume under [ADR 0006](../adr/0006-retain-promotion-eligible-checkpoints.md).
It records checkpoint and plan digests, Experiment identity, held-out
measurements, diagnostics, rationale and suggested use. Both trainers start
fresh. Generator ancestry identifies the policy that produced the examples.
These diagnostics cannot justify promotion or reuse as a training parent.
The value assessment precedes the separate counterfactual evaluation.

Keep the assessment privately with the original plan and attempt history.
Cleanup removes staged inputs and scratch files including the model. Destroy
the runner and tmpfs on every exit, including cancellation or worker loss.
Detach and preserve the assessment volume. If a trained model lacks an
assessment after an interruption or storage failure, flag the attempt as
incomplete for owner review. Never substitute a public upload.

## Local checks

For synthetic checks without games or training, run the following after import.

```sh
GODOT="$(command -v godot)" "$PYTHON" -m unittest \
  ml.tests.test_training_export.TrainingExportTests.test_self_play_dry_run_expands_only_seeded_jobs \
  ml.tests.test_training_export.TrainingExportTests.test_handwritten_merge_binds_receipts_to_private_plan
"$PYTHON" -m unittest ml.tests.test_merge_generation_shards \
  ml.tests.test_value_model.ValueModelTests.test_training_exports_require_complete_family_holdouts
```
