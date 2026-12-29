# Phase 1 human demonstrations

[Issue #258](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/258) covers the private input to the [human comparison](v2-learning.md#phase-1-experiments). This check establishes data eligibility and reproducibility. Strength needs a separate experiment.

## Frozen snapshot audit

At the Phase 1 base `84feb55`, all 19 designated session hashes matched the local recordings. They contained 156 turns across four opening families. The snapshot recorded 11 duplicate decisions and one incomplete or empty team. The remaining 144 decision hashes, legal labels and C0 inputs checked out against the saved projections and original human orders. The audit used those projections without regenerating them. One opening contributed 111 accepted decisions. Preserve that imbalance in reports.

The original snapshot stays frozen. A synthetic Godot check imported a repeated session in both input orders with byte-identical output, added a newly designated opposite-faction session to a new snapshot, and verified that the original could not be overwritten.

## Make a new snapshot

Keep the manifest, session files, snapshot and logs in an owner-only directory outside Git. After [project import](checks.md), set `GODOT` to the Godot 4.6 executable. From the repository root run

```sh
python3.11 -m unittest ml.tests.test_phase1_demos
python3.11 hex-strategy-game/tools/phase1_demos.py "$new_snapshot" "$manifest" "${traces[@]}"
```

Use a private JSON manifest with two required fields.

- `practice` maps each owner-designated trace's raw SHA-256 hex digest to its registered integer scenario seed. Start with the previous snapshot's `sources` and add only newly authorized practice. Supply every listed trace. Unlisted files and the historical tutorial are ignored. Keep diagnostic and creator tests off the list. The manifest is the source of consent.
- `independent` lists the full tactical initial states reserved for independent tests. Include all reservations available at import time. Use an empty list only when none exist. Import rejects reused seeds and matching unit placements across rotations, reflections and faction changes. Before allocating later tests, call `phase1_demos.check_independent(snapshot, openings)` for every ancestral snapshot. For the original snapshot, which predates `families`, rebuild the reservations privately from its source list and traces in a separate snapshot first.

The importer projects pre-turn observations through GameplayAI and checks complete orders against legal actions. Incompatible tactical sequences stop import. Empty, incomplete, illegal and duplicate decisions are counted separately where applicable. Each frozen file contains source hashes, retired geometry hashes, accepted rows and rejection counts. Keep these details private. Never extend an active run.
