# Neural value model (V1)

This package is the first learned evaluator for the game. It consumes schema-v1 JSONL emitted by `PureStateTrainingData` and learns a perspective-relative value in `[-1, 1]`.

## Representation

- fixed 11x11 padded axial grid (supports current maps up to radius 5)
- valid-hex mask
- own/enemy unit-type channels, relative to `perspective_group`
- own/enemy normalized HP and energy channels
- compact global material/resource/turn features
- unknown future unit definitions map to an `other` channel so old encoders do not immediately break

The raw JSONL remains the canonical dataset. Tensor encoding is deliberately outside Godot so the representation can evolve without regenerating self-play games.

## Model

`HexValueNet` is intentionally small: a convolutional stem, two residual blocks by default, masked global pooling over valid hexes, and an MLP value head with `tanh` output.

The network is not wired back into gameplay yet. First we want to measure whether it can predict eventual winners better than the current handwritten evaluator.

## What a value target means

A training label is the **observed terminal result of a self-play rollout**, not an oracle saying which faction is objectively supposed to win the starting position. If Zerg wins a generated game, every visited state gets `+1` from Zerg's perspective and `-1` from Terran's perspective.

That means dataset quality depends on the policies that generate it. The current suite deliberately mixes search budgets and tactical states so the network does not learn only one deterministic policy's narrow behavior. Future datasets should broaden this further with additional policies/exploration and repeated position families.

## Generate self-play data

The game rules are still evolving, so generated datasets should be treated as disposable, versioned artifacts. The batch generator records the current git SHA in both `manifest.json` and every training example's `source.rules_version` field.

Follow the [private training export instructions](../docs/ai/training-export.md)
for a dry run. Handwritten training requires a private plan and seeded
`diverse` jobs. The 46 eligible jobs exclude unseeded legacy starts.
`starter` is ineligible and `smoke` writes diagnostic rows only.

## Train

Use the [manual value workflow](../docs/ai/training-export.md#manual-value-model-experiment)
only with separate approval. The value trainer requires guarded examples to
use `--split-key source.base_scenario_id` with a positive validation fraction
and at least two labeled families. The historical game-level split remains
available for legacy standalone datasets. Keep all private files outside
the repository.

### Decision-quality metrics

Winner-sign accuracy is a coarse state metric: it asks only whether an evaluator predicts the eventual winner's side of zero. Search needs a stricter benchmark because it uses values to choose among candidate plans at the same decision.

`candidate_ranking_metrics` compares every candidate pair with different target values inside a shared `decision_id`. Correct ordering earns one point, a predicted tie earns half credit, and target ties are omitted.

`top_plan_regret_metrics` measures the target value lost by executing the highest-predicted candidate instead of the benchmark-best candidate:

```text
regret = max(candidate target values) - target value of argmax(predicted values)
```

Zero regret means the evaluator selected an actually optimal candidate. Mean regret measures typical decision loss, maximum regret catches catastrophic choices, and the optimal-selection rate reports how often regret is zero.

The counterfactual benchmark exporter now emits alternative candidates sharing a stable `decision_id`. From the Godot project directory:

```bash
bash tools/run_counterfactual_benchmark.sh \
  --preset=starter \
  --out=user://counterfactual_benchmark
```

It writes `candidates.jsonl` plus a `manifest.json`. A candidate target is the weighted terminal return under two explicit assumptions:

- an opponent-plan proposal mixture for the simultaneous first turn
- a continuation-search-budget mixture for play after that joint turn

This is a policy-conditional counterfactual estimate, not an objectively correct or oracle value. The rules SHA, suite version, opponent-mixture version, continuation-mixture version, individual sample weights, and plan signatures are exported so a target can be reproduced and compared only under the assumptions that produced it.

Turn-limit and failed rollouts stay unlabeled. Each candidate therefore reports `labeled_weight_fraction` as coverage rather than treating missing outcomes as draws. `return_stddev` and `estimated_standard_error` summarize disagreement among the weighted policy samples; they are descriptive sensitivity heuristics, not calibrated confidence intervals. Pairwise comparisons use that spread to leave close candidates `uncertain`, and `estimated_best_candidate_ids` may contain more than one candidate.

The `starter` suite currently covers three tactical decisions from both faction perspectives. It is deliberately small: its immediate purpose is to validate the target definition and exercise candidate-ranking/top-plan-regret metrics before scaling the scenario set.

After training a checkpoint, score the same candidate rows with the neural value model, handwritten state evaluator, and planner proposal score:

```bash
python -m ml.value_model.evaluate_counterfactual \
  --candidates artifacts/counterfactual/candidates.jsonl \
  --checkpoint artifacts/value_model.pt \
  --output artifacts/counterfactual_metrics.json
```

Candidate predictions are weighted over the same labeled opponent/continuation samples as their targets. This keeps unlabeled turn limits out of both sides of the comparison.

## Generalization experiment

**Value Model Experiment (private)** is manual only. Follow the
[operator instructions](../docs/ai/training-export.md#manual-value-model-experiment).
It compares CPU-trained `HexValueNet` and the handwritten evaluator on the
same held-out nonterminal examples. A separate same-commit counterfactual
suite (default `curated`) measures ranking and regret for both evaluators and
the planner proposal. Only aggregate scores reach the summary. There are no
downloadable datasets or checkpoints.

These experiments are still directional, not production-quality benchmarks. The eventual strength benchmark is direct gameplay: identical search driven by the neural evaluator versus identical search driven by the handwritten evaluator. Opponent interestingness should be tracked separately from strength.

## Test

```bash
python -m unittest discover -s ml/tests -v
```

Python tests use synthetic schema-v1 examples only; they do not generate self-play games or call an API. Godot's normal headless suite includes cheap self-play structure/provenance regressions.
