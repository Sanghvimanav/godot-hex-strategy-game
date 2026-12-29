# Economy transfer suite (#127)

The [single approved attempt](sealed-results.md) reached the sample cap with no resolved games. Its authorization is consumed.

This adapter requires independent approval before use. The public tests grant no qualification or dispatch authority. The separate `full-game-v2` contract keeps [the v1 statistics and safeguards](full-game-gate.md) and pins the full policy configurations in the [#158 roster](../../hex-strategy-game/tools/sentinel_screen.py) under the measured policy revision. V1 remains available for historical comparisons. The candidate and champion stay unchanged.

## Public checks

After importing Godot 4.6, put the executable named `godot` on PATH and run from the repository root.

```sh
GODOT="$(command -v godot)" python3.11 -B -m unittest -v ml.tests.test_economy_transfer ml.tests.test_confirmation ml.tests.test_full_game_gate
```

The [tests](../../ml/tests/test_economy_transfer.py) exercise public one- and three-turn pairs with both seats and a separate profile, standalone replay, altered submissions, a late seat, approval drift and a consumed synthetic claim. Reserve seeds 101 through 106 and their geometry for diagnosis. Public starts cannot qualify. These are interface checks, with no estimate of resolution or strength.

## Rules used for confirmation

The [installed worker](../../hex-strategy-game/tools/economy_transfer.gd) uses elimination only with the canonical simulator. Resolve the entire joint turn before checking elimination, including turn 60. Simultaneous elimination draws. Survivors at the cap remain unresolved. No Command objective is added. Results cannot establish Command safety.

The radius-six open board uses the six unit definitions and initial health and energy of Zerg vs Terran v2. SHA-256 bytes of the decimal opening number vary deployment. Three deposits follow the Scout, Excavator and Fester. Four more are central, split across flanks or positioned for asymmetric expansion according to the opening number modulo three. Even openings give each seat three people and odd openings start empty. Verify extraction and production availability against the legal action generator. Freeze equal sample sizes in all six combinations. The [adapter](../../hex-strategy-game/tools/economy_transfer.py) independently reconstructs each initial state and rejects duplicate unit and resource geometry up to rotation, reflection and relabeling within the run. This is a constrained set of open boards with shared placement templates. It cannot establish transfer to arbitrary terrain. The evaluator must separately check the complete exposure inventory.

Each seat has a fresh interruptible local planner per game. Elapsed time covers observation through commitment. Stop waiting at 4,990 ms to reserve 10 ms for commit and reject any decision exceeding 5,000 ms. Sentinel retains its 4,500 ms refinement cutoff. Balanced publishes 2×2 at stage one and 4×4 at stage two. Sentinel keeps 4×4 throughout. Stage zero uses the full configured settings for rest. Record effective settings, stage, interruption status and Sentinel refinement stop and deadline poll. An interruption denotes a published stage below two or a refinement deadline. Replay verifies these fields for consistency with the approved profile and stage. Either may use the legal rest fallback. Log published stage and work, including root and total simulations of the published decision. This excludes discarded work. The external timeout bounds the whole pair including process startup and replay.

Reconstruct legal actions against the seat observation, validate submissions with the server and replay recorded orders in a separate process with fresh observation memory. Compare views, feedback, state chain and adjudication. Replay shares the simulator and cannot authenticate timing, policy origin or detect common rules bugs. The independent reviewer can compare `TransferSuite().replay_saved(pair_folder)` to the archived manifest and traces on the exact checkout. Never report missing independent findings as cleared.

## Private use

The evaluator checks installed identity without opening access. Use `confirmation.preflight` for read-only checks and `confirmation.check_claim` against the persistent ledger. Only `confirmation.run` reserves the pool atomically and starts the approved adapter. Preserve interrupted evidence and the claim even on failure. An interrupted pair cannot count. The same externally approved freeze must bind all review findings. No automatic promotion, retry or default change follows any verdict.
