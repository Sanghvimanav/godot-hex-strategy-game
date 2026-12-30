# Offline V2 learning rehearsal

From the repository root, give the rehearsal its own new directory.

```sh
root=$(mktemp -d)
python3.11 -B scripts/factory_learning.py --root "$root" --stop-after 1
python3.11 -B scripts/factory_learning.py --root "$root"
python3.11 -B scripts/factory_learning.py --root "$root"
```

The first call stops after one generation and two synthetic charges.
The second continues from the saved child. It ends at `human_test_hold`
with four synthetic charges. The last call returns the same result.
The hold represents an owner decision in the rehearsal. There is no playable
build, creator invitation, result input or automated release of the hold.

Each generation pairs the parent against itself, fits a tiny predictor from
the observed decisions and terminal labels, then compares the frozen child
and parent against a fixed reference. Factions swap within each pair.
Only the synthetic training examples feed the fit. The public summary
reports lineage, aggregate scores and accounting. Keep the local files
outside Git.

No live controller, permit, private recordings, real worker, network,
schedule or gameplay defaults are involved. These examples cannot show
playing strength or support promotion. Measured Phase 3 work still requires
a separate decision and the [V2 operating protocol](../ai/research-controller.md#v2-bounded-local-work).

## How to inspect the run

`learning.json` contains each generation's decision rows, model, parent and
training digests, comparison arms and synthetic reserve and finish events.
Each synthetic actor observes a feature and a signed signal. Correctly guessing
the sign beats an incorrect guess. Equal performance draws. Both actors use
the parent in practice. The fit averages reward-weighted action signs for
each observed feature and preserves the parent coefficient on draws. The
fixed reference always chooses positive. Generation two revisits the first
feature and introduces a second one. The same two validation pairs use
a distinct signal magnitude. Compare the parent and child on both pairs.
Scores count draws as half.

The rehearsal uses `experiment_records.check_pools` on the entire seed split
and `research_resources.budget_summary` to validate and sum the events.
One synthetic second represents one unit per training or comparison step.
The two generations account for 10 and 12 toy games respectively. No clock
measurements or charges enter the live ledger.

A directory lock serializes callers. Each atomic replacement commits one
complete generation including its charges. A torn pending file can be
discarded on retry. Uncommitted arithmetic may repeat. Committed generations
are checked against pinned v1 digests without refitting. An intentional
change to fixture data or behavior requires reviewing the new prefixes and
versioning the state. Retain the directory between calls. Deleting the
saved state loses the run. Never use a controller directory for this test.
