# Local research recovery

Use `Recovery(Controller(root))` from `hex-strategy-game/tools/research_recovery.py`.
Keep the controller root on a private local volume outside Git. This fixture
interface records decisions only. It launches no processes, reserves no capacity
and writes no GitHub records. Run its interrupted-worker examples from the repo root.

```sh
python3 -m unittest discover -s ml/tests -p test_research_recovery.py
```

## Restart after interruption

1. Queue the frozen plan and start the controller. Read the current attempt ID
   from `controller.status()["experiments"][experiment_id]["attempt_id"]`.
   Before work begins call `recovery.assign(experiment_id, attempt_id, worker, games)`.
   The first assignment fixes an ordered list of unique IDs for every planned game.
   Worker IDs identify individual worker instances. Use short lowercase alphanumeric
   IDs with underscores or hyphens. A fixture has one worker per attempt.
2. After restart use a fresh controller with the same root. Call
   `recovery.reconcile(experiment_id, attempt_id, live_workers, receipts)`
   with a verified set of live worker IDs and all known completions for that
   attempt. If liveness is uncertain, wait for a reliable inventory. An empty
   set means all workers are known absent. Each receipt contains only
   `game_id`, Challenger `outcome` (win, loss, draw or unresolved) and
   `sha256` (64 lowercase hex digits for the result). The fixture producer
   supplies these facts. Live Arena provenance verification remains separate.
3. Inspect `abandoned`, `results` and `pending`. Identical completions and stale
   attempts leave the journal unchanged. A conflicting receipt rejects the batch.
   Reconcile late evidence before deciding to retry. Missing files never convert
   a completed game back to pending. A returning worker clears its abandoned
   status across restarts. A retry requires a new confirmed absence.
4. Only `recovery.retry(experiment_id, attempt_id, reason)` advances a lost
   attempt. It requires a running controller, pending games and a plan allowing
   retries. Assign exactly the returned pending list under the new attempt ID.
   Always check capacity separately before actual work. A stop still permits
   evidence collection. Sealed plans cannot be assigned. This procedure does
   not change the no-retry rules for bound GitHub Workflow attempts.

## Local retention

Keep compact versioned Experiment records and Evidence manifests in Git.
The local queue journal retains attempt history independently of the disposable
SQLite index. Store private files immutably under
`<root>/artifacts/<attempt_id>/<sha256>`. Register each expected digest with
`recovery.register(experiment_id, attempt_id, digest, kind)` while that attempt
is current. Classify files as `trace`, `important` or `retained_checkpoint`.
Keep retained checkpoints in durable external storage with their location and
rationale in the Evidence manifest. Local retention also protects archived copies.

Once all games have receipts, link the compact manifest through
`controller.link_evidence`. After verifying it covers a particular ordinary
development trace, attest that with
`recovery.release(experiment_id, source_attempt, digest, reference)`.
The reference must already be linked. The controller does not fetch a remote
manifest. Unreleased files stay protected regardless of age or storage pressure.

`recovery.expire(experiment_id)` audits registered artifacts and deletes only
verified, released development traces at least 30 days past registration.
The report groups availability by source attempt and digest. Investigate missing,
corrupt, unreadable or unsafe files separately. If interrupted between deletion
and journal commit, a subsequent audit reports the file as missing. Never infer
successful expiry from absence. Keep the private artifact tree stable during
audit and run maintenance separately from active worker dispatch.

## Retire a failed no-retry attempt

After the worker has exited and all launched games and elapsed seconds have
been charged in a failed settlement, reconcile a verified absent worker and
all known completions. An absence recorded before settlement is insufficient.
Reconcile again after settlement even if the worker was already missing.
Inspect each outstanding ID and the saved receipts.
If no retry was authorized, call
`recovery.acknowledge_failure(experiment_id, attempt_id, pending, reason)`
with the entire ordered missing list. This permits unrelated work after an
explicit resume where required. It preserves the missing IDs, failed result,
original charges and protected traces. A worker return or new partial progress
requires renewed reconciliation. Never acknowledge uncertain worker state.

## Preview supervised interruptions

Pass the ordered JSON array of original queued plans with their frozen seeds.
The controller reads one published snapshot and starts no workers.

```sh
python3 hex-strategy-game/tools/research_controller.py --root "$root" recovery-preview "$plans"
python3 -m unittest ml.tests.test_research_replacement
```

Supply `--live-workers '[]'` only after verifying that all workers have exited.
For live workers pass their JSON ID array. Omitting the inventory keeps
outstanding assigned games uncertain. Use `Recovery(controller).preview(plans,
live_workers=verified_set)` for the same report. Each arm lists completed IDs,
receipt source attempts (`receipt_attempts`), missing, active, uncertain and
unstarted IDs. Completed means reconciled compact receipts. Verify the original
artifacts separately before accepting results. Unstarted arms need their ordinary
supervised decision. Reconcile uncertain workers and late receipts first.

If a trace was written before interruption but its receipt is absent, the
preview lists its digest under `pending_artifacts` and keeps outstanding IDs
uncertain. Both preview and replacement admission check for files written
before registration. Verify the artifact against the frozen plan, register
its digest if needed, reconcile its receipt
and review the remaining IDs again before acknowledging failure. Replacement
approval stays unavailable while a trace lacks registration or a receipt.

## Authorize one linked replacement

After failure settlement, absence reconciliation and acknowledgment, review
the paused snapshot, remaining seconds and exact missing IDs. The arm's
`approval_sha256` identifies the scope for separate owner approval. A digest
alone grants no permission. Never feed preview output directly into dispatch.
The trusted supervised caller checks its authorization, current external limits
and worker inventory, then uses the approved digest with a fresh worker ID.

```python
with recovery.replacement(plans, original_experiment_id,
                          live_workers=verified_set, approved_sha256=owner_approved_digest,
                          admission=admission, worker=fresh_worker_id) as job:
    supervised_worker(job)
```

The context rechecks scope and admission and atomically reserves and assigns a
new linked Experiment. It accepts single-stop, no-retry development plans outside
iteration and simulation. It keeps the original plan except for the new record ID.
Use only `job["games"]` in order and `job["seconds"]` for the remaining time cap.
Use the returned `experiment_id` and `attempt_id` for receipts, polling and
settlement. Poll before launch and during work. The worker must call
`admission.finish` once for actual usage, including failures. On exit the
controller pauses or preserves a stop. An unsettled reservation stays open
until reconciled. Repeated approval fails. No campaign or check-in state changes.
