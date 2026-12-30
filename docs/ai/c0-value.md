# C0 seat value for Phase 2 arms C and D

Use the same [replay-verified reference games](phase2-outcomes.md) and [seat-score labels](phase2-value.md) as #263. The private operator checks the frozen 32 vanguard and 16 back-line games and the retained #271 policy file digest. Pass its decoded JSON to `c0_value.fit(train, held, reservation, policy, evidence=pins)`. The fit checks the policy recipe and replay evidence. The operator retains the returned model and report privately and checks the descriptor against the serialized model bytes before comparison.

## Representation

Each occupied hex contributes the same 28 channels as C0, including the visible units' summed condition and capability vectors. Apply the frozen 12-channel input projection and ReLU from the 1,000-update SGD policy (seed 225). Compute two sums per seat, one unweighted and one weighted by 1 / (1 + hex distance to that seat's opposing Command). A shared hex contributes its embedding to both seats. An empty seat contributes zeros. Concatenate own sums first. The value branch shares C0's first layer only. It skips the full-board convolutions, attention and order scoring to limit leaf cost.

Fit a 48 → 8 → 1 tanh head with sigmoid output using 150 full-batch AdamW updates, learning rate 0.01, weight decay 0.01 and seed 225. Minimize binary cross-entropy with soft draw targets. Standardize using training means and population standard deviations (floor 0.25), then fold that transform into the first affine layer. The export binds the canonical policy and training digests. Both arms use the same frozen fit. Only nonterminal successors projected back to the seat enter the model.

## Diagnostics

The report compares against the training faction means using #263's MSE, MAE and ten-bin calibration metrics. Break down held errors by faction, by zero-based game index in the held list and by turn (1–5, 6–10, 11+). Omit empty slices and exclude all capped games from labels and errors. Correlated seat-turns give longer games more weight. The holdout is internal to this fit and may overlap earlier policy work. Playing strength and end-to-end time require the separate matched comparison.

After importing the Godot project, run `GODOT=godot python3.11 -m unittest ml.tests.test_c0_value -v`. The public probe uses synthetic weights and outcomes.
