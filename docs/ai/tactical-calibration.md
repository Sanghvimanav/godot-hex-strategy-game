# V2 tactical calibration

[Sentinel versus Balanced on the public six](tactical-six-results.md) is a
12-game diagnostic. Its rate cannot estimate throughput on new starts,
self-play or a training cycle. This adapter compares frozen Sentinel
(development reference) with Balanced (benchmark champion) on generated
validation openings. Neither promotion nor a training source is available.

## First local calibration

At `5a755af`, four games on two deep-wing openings took 24.54 worker
seconds, charged as 25 seconds at USD 0 incremental cost. Both pairs
replayed successfully. Sentinel lost both Terran games by Command capture.
As Zerg it won once by elimination and lost once by Command capture.
No games reached the turn cap.

The worker produced 74 usable validation examples and zero training rows.
That short run corresponds to 587 games and 10,855 usable examples per
worker-hour. Planning took 19.48 seconds, turn resolution took 0.012 seconds
and example export took 0.005 seconds. The rates include startup and replay.
Two openings from one family cannot establish playing strength or predict
self-play throughput. Keep seeds 20201 and 20202 out of training and fresh
comparisons.

The [Experiment record](v2-pilot/records/exp-v2-calibration-5a755af.json)
and [evidence manifest](v2-pilot/evidence/exp-v2-calibration-5a755af.json)
preserve the frozen settings and measurements. The plan, accounting receipt
and eight evidence files matched their recorded hashes at consolidation.

## Controller interface

Use `hex-strategy-game/tools/tactical_calibration.py` from an imported,
committed checkout. No function activates a campaign. Keep files private.

1. Check prior reservations and set aside independent
   [opening families](tactical-openings.md). For example, reserve validation
   seeds 20201 and 20202 for four calibration games, 20301 and 20302 for
   later comparisons, and 10201 and 10202 for training. Exclude previously
   exercised openings. The one-turn fixture uses 20001.
2. Call `preflight(godot, seeds, seconds_cap)` with the calibration seeds
   only. This reads the local revision, hardware and Godot version without
   playing. Freeze the returned JSON in the planned Experiment record.
   It includes the opening digest, full policy configurations, rules, 60
   turns, 5 seconds per decision, one worker and zero incremental USD.
3. Only after separate owner approval and controller admission, reserve both
   games before each call to
   `run_pair(plan, seed, folder, godot, remaining_seconds, authorized=True)`.
   Supply a new absolute folder under a private directory outside the
   checkout. The controller owns unique dispatch, shared resource checks,
   deadlines and cumulative accounting. Pass the remaining approved time,
   including earlier work and failures. Keep a margin for finalization.
4. Save each returned receipt and bind the SHA-256 of each `attempt.json`
   in the evidence manifest. The worker replays both games before exporting
   `validation.jsonl`. A failure writes an attempt and propagates the error.
   If killed without a receipt, reconcile with the controller before reporting.
   Never infer zero time or rerun automatically.
5. `report(plan, folders)` recomputes metrics from saved games and checks
   example bytes and receipt digests. Include **every** attempted folder.
   Check pending seeds and failures. For independent verification at the
   frozen revision use `verify_pair(plan, folder, godot, remaining_seconds)`
   on successful folders. Godot reconstructs observations and outcomes.
   Verify receipt hashes externally since wall times cannot be replayed.

## Reading a report

Worker time spans each dispatch through replay and example export, including
failed attempts. Separate timings cover authoritative turn resolution,
decision making and example extraction with serialization for accepted
pairs. Other time includes process startup and replay. Account separately
for controller overhead and any subsequent audit.

A usable validation example is a replayed player observation with orders
and positive root simulations. Capped games can supply examples without
a resolved value label. Training rows always equal zero. Rates count games
in complete verified pairs and usable examples per total worker-hour.
Failed pairs cost two game slots and contribute neither games nor examples.
Each policy has overall and faction results, including termination counts.
Score excludes caps and gives draws half credit. The sensitivity column
scores each cap as a loss. Missing denominators yield null.

Run synthetic checks only with
`GODOT=godot python3.11 -m unittest -v ml.tests.test_tactical_calibration`.
