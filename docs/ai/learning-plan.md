# C0 learning plans

The [registry](../../hex-strategy-game/tools/learning_registry.json) records
the [E04-C decision](phase1-e04c.md). The recommendation is for learning.
The paired play control remains at update 200 and no learned checkpoint has
proven stronger in play. The registry has no connection to gameplay defaults,
campaign activation or promotion.

Use the offline planner for new C0 fits. First verify the ordered E04-B
1,000-decision training prefix, 44 held decisions and exclusions as in
[E04-B](phase1-e04b.md). Keep all files and output private. Supply a JSON
request with the following fields, substituting actual lowercase hashes.
Use the digest of the ordered training rows for data and of the frozen
allocation plus ordered held rows for split, using full_game_dev.digest.
Use the complete Git commit of the intended training code for revision.

```json
{
  "model": "C0", "dataset": "E04-B", "teacher": "Sentinel-4x4",
  "decisions": 1000, "held": 44,
  "data_sha256": "<64 hex>", "split_sha256": "<64 hex>", "revision": "<40 hex>"
}
```

```sh
python3 hex-strategy-game/tools/learning_plan.py "$request"
python3 hex-strategy-game/tools/learning_plan.py "$request" --version c0-v1 \
  --overrides '{"steps":500}' --snapshot "$new_private_plan"
```

The first command prints a dry run with field sources. The second also
creates a snapshot once. Neither reads training data or starts work.
The planner checks declared compatibility and identity formats. The caller
must verify the actual artifacts and code against those identities before
using the plan. Keep evaluation games out of training. Value and opponent
prediction need their own contracts because their labels differ.

A pin replaces the recommendation. Explicit overrides apply last. Vary
optimizer (SGD or AdamW), rate (positive through 1), steps (above 200),
sampler_seed or seeds (distinct initialization seeds). Use nonnegative
63-bit seeds. Overrides are experimental and never edit the registry.
Keep fixed coordinates, 16 different decisions per batch and no demonstrations.
Add new recipe versions with evidence, selection criteria and a history entry.
List candidate versions under experimental until separately reviewed.

In Python use learning_plan.resolve(request) and save(plan, path) before
a separately authorized fit. replay(path) checks the snapshot digest
without reading the current registry. c0_fits(plan) returns one set of
keyword arguments per initialization for phase1_fit.fit with the verified
rows and nonempty held split. Supply the controller poll and checkpoint
callbacks to retain weights from both updates in the same fit. The digest
detects changed content. Keep the original receipt independently for audit.

## Private C0 recovery

For a separately authorized fit use `c0_recovery.fit_c0(rows, held, allocation,
poll, plan=plan, seed=seed, root=root, run=run, until=step)`. Use a private
directory outside Git, a unique run ID per initialization and a single writer.
Supply `digest(rows)` and `digest([allocation, held])` in the plan. The adapter
checks both against the actual ordered inputs. The caller verifies code revision,
data provenance and exclusions. Use the same CPU environment and deterministic
callbacks throughout. The optional `checkpoint(step, weights)` callback still
receives independent weights at the 200-update control and planned endpoint.

Each call advances to an absolute completed update and publishes an exclusive
owner-only file. Keep the returned Checkpoint path and SHA-256 in a separate
private journal. Pass that receipt as `resume`, the same run and seed, and
the replayed original plan for the next interval. The file contains the full
plan, model, optimizer, completed update, ordered batches, sampler RNG and
CPU torch RNG. Fixed-rate C0 uses no scheduler, rotations or demonstration
draws. Every interval polls before its first update, including resumes between
the regular five-update checks. A rejected poll prevents publication and
leaves prior checkpoints intact.
Registry changes do not affect recovery. A changed recipe, split, data,
revision or optimizer requires a new run.

Use `warm_start=WarmStart(receipt, parent_run, parent_step, changes)` with
a fresh run ID and explicitly resolved child plan to reuse only compatible
C0 parameters. Record intentional changes and the parent digest even for
legacy raw state dictionaries. For legacy files independently verify parent
identity, step, feature semantics and training eligibility first. Tensor keys,
shapes, dtype and finiteness are checked. All optimizer and sampling state
starts fresh. Exact resume requires a complete recovery file.

For retention review pass the complete private recovery receipt inventory
to `cleanup_candidates(inventory, pinned=..., evidence=...)` with digest sets
for all pins (including external references) and selected or archived evidence.
It lists only superseded recoveries, protects the latest per run and every
referenced parent, and aborts on corruption. It deletes nothing. Keep legacy
parents outside recovery cleanup and archive selected evidence per
[ADR 0006](../adr/0006-retain-promotion-eligible-checkpoints.md).
