# Experiment record lifecycle

## What is an Experiment

An Experiment is a time-bounded, measured comparison of one Challenger AI and the Handwritten evaluator under one frozen code revision, rules version, benchmark, model architecture, and training configuration. It begins with a decision question. Changing any controlled condition begins a new Experiment record.

CI smoke tests, setup checks, and failed runs with no measured AI evidence are not Experiments.

## Proposed GitHub lifecycle

For implemented recovery behavior see [agent operations](agent-operations.md#completion-trigger-and-recovery).

The repository holds the canonical versioned JSON record under this directory’s `records/` subtree, and `catalog.json` indexes records. Compact immutable Evidence manifests live under `evidence/` and generated human-readable views under `views/`. A planned record is created before a measured run, its ID is passed to the run, and successful dispatch binds the record to the run ID, attempt, and immutable commit SHA before it becomes in progress, completed, or invalidated. Completion verifies that binding before writing results. Temporary evidence-retrieval failures keep a record in progress for retry. A failed Workflow attempt with no measured evidence is irrecoverably incomplete and invalidates its record; retrying is out of the initial lifecycle scope. Only contradictory or irrecoverably invalid evidence invalidates a record. Contradictory evidence is retained in a linked retrospective Backfill that records the actual observed conditions.

Completed results remain historical facts. Later corrections are dated amendments. Completed records include the decision question, controlled conditions, provenance, data-source labels, measurements, interpretation, contemporaneous Promotion-gate verdict, and the reasoning for whether evidence is conclusive.

## Evidence and consolidation

GitHub Actions artifacts are immediate evidence. Periodic result consolidation commits completed records and one compact immutable `evidence/<experiment-id>.json` manifest to the repository. A manifest preserves normalized measured metrics and frozen provenance, source run and artifact URLs and IDs, and SHA-256 digests for the merged Arena manifest and lifecycle receipt; it excludes raw traces, model binaries, copied artifact payloads, and analysis. Interpretation, conclusions, and next decisions remain in the Experiment record and its derived view.

## Untracked measured runs and Backfill

Measured workflows without a planned record ID are allowed to complete. They are flagged as untracked and converted into clearly marked retrospective Backfill records. A run whose evidence contradicts its planned record is likewise captured as a Backfill after the original record is invalidated. The Backfill identifies the absent or invalidated plan, infers a decision question from available inputs and artifacts when credible, and otherwise marks the question unknown. Either kind may seed a new, properly planned follow-up Experiment when its measurements suggest a worthwhile question.
