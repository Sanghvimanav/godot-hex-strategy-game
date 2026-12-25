# Reviewing AI Arena recovery

Run **Review AI Arena recovery** manually from the default branch. It reads completed manual AI Arena runs from that branch in this repository over the last 14 days, plus older runs bound to in-progress Experiments. Legacy uploads with a root manifest and no lifecycle receipt cannot supply measurements.

Download `arena-recovery-review` and inspect `artifacts/source-runs.json`. An empty list is a valid result. Compare any proposed `docs/experiments` records, evidence manifests and flags against the checkout. Review invalidations and inferred backfills before submitting accepted changes through a separate PR. The workflow has read-only repository access and never starts another Arena run. For individual completions, the local `hex-strategy-game/tools/collect_ai_arena_completion.py` command remains available.
