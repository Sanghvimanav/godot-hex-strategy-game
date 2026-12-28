# Mirrored development report

Use this offline check before widening a comparison. The `track-a-v1` development
dataset reserves 710013, 710014, 710057, 710068, 710069 and 710070 for diagnosis.
The Experiment pool registry rejects reuse for fresh validation, sealed
confirmation or training. Keep the batches, history and raw evidence local.
These commands never authorize or run an Experiment.

```sh
tool=hex-strategy-game/tools/mirrored_report.py
python3.11 "$tool" init history.json baseline.json
python3.11 "$tool" check history.json candidate.json
python3.11 "$tool" record history.json candidate.json
```

Initialize once with a reviewed complete reference batch. Choose a separate
history for each rules, opening, opponent and budget combination. Preserve
earlier histories. Pin the history location in the comparison plan and never
initialize a missing history automatically. No measured baseline ships here.

`check` reads only. `record` compares under an exclusive writer lock and atomically
appends a complete, comparable batch to the JSON history, even if a regression
blocks progression. Each seat keeps its best result across all batches, with
the earliest receipt breaking ties. Never submit the same receipt twice.
Invalid batches leave the history unchanged. Keep the adjacent lock file
in place. Back up this local history with its supporting Experiment records.

## Input contract

The caller must first verify the exact expected receipts against the frozen
plan and replay evidence through the Arena verifier. Derive each row from
that verified game, including its actual terminal status. The report trusts
this summary and cannot authenticate a self-asserted `verified` flag. Include
one row for each Challenger faction (`terran`, `zerg`) per seed. The example
below shows just one synthetic row, so it will block as incomplete.

```json
{
  "schema": 1,
  "pool": "development",
  "protected_set": "track-a-v1",
  "policy_revision": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "conditions": {
    "rules_version": "v4",
    "opponent": "balanced",
    "opponent_revision": "cccccccccccccccccccccccccccccccccccccccc",
    "decision_time_budget_ms": 5000,
    "own": 4,
    "replies": 4
  },
  "games": [{
    "scenario_seed": 710013,
    "challenger_group": "zerg",
    "opening_sha256": "00000000000000000000000000000000000000000000000000000000000ad57d",
    "receipt_sha256": "b000000000000000000000000000000000000000000000000000000000000001",
    "outcome": "loss",
    "status": "terminal",
    "verified": true
  }]
}
```

Use full lowercase Git SHAs, the frozen rules identifier, exact opponent
profile and revision, and shared search limits. The opening digest identifies
the same canonical starting position in both games. Use the receipt's
evidence SHA-256 for the individual game. Outcomes are Challenger-relative
`win`, `draw` or `loss`. A turn limit or unresolved game always blocks.

## Decision

The supervised caller can use `mirrored_report.check(history, batch)` with
decoded objects. Bind the policy revision and all conditions to the proposed
plan, reject exceptions and require `allow_progression` to be true. Also
enforce the plan's own targets and independent admission checks. History is
a schema 1 object with an ordered `batches` array.

The CLI emits JSON. For check and record, exit 0 means all twelve seats
retained or improved. Exit 1 blocks on regressions or evidence errors.
Inspect `seats` for the best and current receipt, policy and verdict, and
`errors` for missing evidence or incompatible conditions. Exit 2 indicates
bad input, history or I/O. Successful initialization exits 0 with
`allow_progression` false.

Run `python3.11 -m unittest discover -s ml/tests -p test_mirrored_report.py -v`
for synthetic examples, including the six passing targets with a Baneling
Flank 710013 Zerg win becoming a loss. Value Model Tests discovers these
checks on every PR.
