# Evidence audit and preflight for #111

> **Phase 1 update.** The [owner-designated demonstrations](v2-learning.md#phase-1-experiments) supersede the historical training exclusion below for this generation. The old benchmark remains reproducible. Its results cannot assess models trained on these openings.

The eleven GitHub issues were open at review. All revisions below are ancestors of
`4550cd3` in Sanghvimanav/godot-hex-strategy-game. Check with
`git log --oneline e5b0dea..4550cd3`. Reachability establishes local implementation
evidence only. It cannot establish deployment, artifact availability or closure.

| Issue | Revision | Reusable evidence |
| --- | --- | --- |
| [#90](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/90) | db21f36 through 6b2d108 | Record system and historical neural comparison |
| [#91](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/91) | db21f36 | JSON validation, catalog and views |
| [#92](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/92) | f7b43f9, 9134a46 | Merged Arena compilation and completion |
| [#93](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/93) | 8205088, 2a61e81 | Frozen conditions, source roles and training lineage by ID |
| [#94](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/94) | b6e3037 | Cycle capture and training sources |
| [#95](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/95) | 6b2d108, 75af6cf | Neural Arena and separate Small Arena backfills |
| [#96](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/96) | db2ea3f through 4550cd3 | Lifecycle spec implemented across the next four changes |
| [#97](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/97) | db2ea3f | Run identity binding and receipts |
| [#98](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/98) | d65b160 | Completion collector |
| [#99](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/99) | 0436ac0 | Missing evidence recovery |
| [#100](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/100) | 4550cd3 | Untracked and contradictory evidence backfills |

The historical JSON retains diagnostic summaries with incomplete provenance.
Preserve original gate verdicts. A legacy pass cannot authorize promotion.

## Before comparison

Run the read-only check separately from historical validation. Exit 0 means
the declared inputs are compatible with the requested purpose. The check
does not launch a run, verify the candidate freeze or grant promotion.

```sh
python3 hex-strategy-game/tools/experiment_records.py check-pools \
  --record plan.json --registry "$PRIVATE_REGISTRY" --purpose selection
python3 -m unittest discover -s ml/tests -p test_experiment_records.py -k test_pool -v
```

Use a version 1 Experiment record with one evaluation source ID matching
`frozen_conditions.fixture_or_seed_source`. Declare every training source in
`data_sources` and `pipeline.training_source_ids` (empty list for no training).
Keep the complete registry outside Git with the evaluator. Example synthetic inputs follow.

```json
{
  "datasets": [
    {"source_id":"screen","pool":"validation","seeds":[555]},
    {"source_id":"opened","pool":"sealed","seeds":[556]},
    {"source_id":"fresh","pool":"sealed","seeds":[557]},
    {"source_id":"blind","pool":"human","seeds":[558]}
  ],
  "retired":["opened"]
}
```

Development allows diagnosis, validation allows selection, sealed allows
confirmation after freezing, and human allows human_evaluation on independent
games. Only separate development datasets with `"training":true` can train.
Append inspected sealed IDs to `retired` and retain their definitions permanently.
They become development diagnostics. In the example, confirmation rejects
`opened` and accepts `fresh`. A replacement reusing 556 fails even under a new ID.

Group swaps and repeats in one dataset. List all opening seeds and include
`trace_sha256` as an array of SHA-256 digests of original trace files whenever
present. Carry original digests into derived data. Checks cover declared
identities only and depend on the evaluator retaining the registry history.
The [built-in reservations](../../hex-strategy-game/tools/known_datasets.json)
include the seven inspected Balanced traces (tutorial included) under
`balanced-seven`, the other public full Arena seeds for diagnosis and
the diverse self-play variation seeds for training. No private confirmation
openings or raw games are included.
