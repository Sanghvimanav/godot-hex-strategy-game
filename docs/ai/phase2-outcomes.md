# Verifying outcome labels (#278)

## Read-only audit

The five Phase 1 exports for #260 and #261 contain 386 observed starts. Each has a reference game and an exploration game, each with an identical replay. Two additional narrow games are outside this audit. All 772 full-root originals lack an explicit outcome. **Zero qualify for value supervision.** The larger archive includes more eliminations than the 59 in the initial issue.

| End reason | Phase 1 excluded | Phase 2 train accepted | Phase 2 held accepted | Phase 2 excluded |
| --- | ---: | ---: | ---: | ---: |
| Command | 561 | 19 | 11 | 0 |
| Elimination | 122 | 6 | 4 | 0 |
| Simultaneous Command | 61 | 5 | 0 | 0 |
| Turn limit | 28 | 0 | 0 | 3 |
| Total | 772 | 30 | 15 | 3 |

The separate Phase 2 reference generation retained original simulator outcomes. All 48 replay pairs passed the receipt and history checks. Two training caps and one held cap supplied no score. That leaves 676 training and 404 held seat-turns. Reply diagnostics can still use legal observed turns from verified capped games. No game was rerun, repaired or relabeled for this audit. Any future repair requires a separate version with links to its source evidence.

## Trust boundary

The private reader must first verify the completed controller record, frozen allocation, reader, manifest, two independent launch files per game, settled receipt and retained checkpoint. Use the original corpus index bytes. Never derive a replacement index or receipt from the pairs being tested. The generation worker wrote each ordered split, seed and canonical trace digest only after matching the entire fresh deterministic replay, including every board hash and the terminal outcome. The offline verifier checks those original results without launching Godot.

With the private reader and `hex-strategy-game/tools` on the Python path, run this read-only check against that generation.

```python
import json
from read_pairs import directory, load
from phase2_data import verified
from phase2_outcomes import Generation

reservation, train, held = load()
plan = json.loads((directory / "predeclared.json").read_bytes())
receipt = json.loads((directory / (plan["experiment_id"] + "-receipt.json")).read_bytes())
pins = Generation((directory / "corpus.json").read_bytes(), receipt, plan["frozen_conditions"])
training_games, held_games = verified(train, held, reservation, evidence=pins)
```

Pass the same pairs and pins into [value fitting](phase2-value.md) and [reply preparation](phase2-replies.md) within an approved experiment. An incorrect index, split, source, outcome or replay invalidates the whole batch. Only confirmed draws supply a neutral label. A terminal reason alone never determines the winner.

## Versions

New `tactical_generation_v2` records retain the request seed and arm, initial opening, game ID within the generation, completed turn count, outcome, reason, final state SHA-256 and source digests for the generator and Command rules. Verify them with matching source files. The frozen revision identifies the full simulator and generator checkout. The final state reference must equal the last replayed turn's state hash. Only pre-turn observations and legal inputs reach the position model.

The unversioned reference generation at `7d71a5d` predates those extra fields. Its receipt-bound index and frozen plan supply the revision and game identity. The history supplies the completed turn count and last state hash. It still requires an explicit winner or draw for every resolved game. This exception is limited to that revision and preserves the exact original trace bytes and checkpoint lineage.
