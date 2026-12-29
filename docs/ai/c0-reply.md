# C0 D reply prediction (#288)

Pass the [verified reference pairs and generation pins](phase2-outcomes.md) to
`c0_reply.fit(train, held, reservation, evidence=pins)`. Freeze the returned
model as sorted JSON. Retain its report privately. This diagnostic uses 32
vanguard games for training and 16 back-line games for scoring. The same API
accepts smaller synthetic splits for tests. Capped games retain order labels.

Each observation supplies the visible enemy's current and maximum health and
energy, distances to both Commands and the nearest observer unit, both visible
roster sizes and observer faction. Only the target reads a played order.
Predict action key (13 named keys plus other) jointly with signed endpoint
progress toward the observer Command, clipped to [-2, 2]. Ties retain source
order. Rank a fixed source pool by summed actor logits. With identical actors
in every plan the log normalizers cancel. Zero visible actors require no
network evaluation.

A CPU double network uses ten inputs, 16 tanh units and 70 output logits.
Fit full-batch cross entropy with Adam at 0.01 for 200 updates, seed 288.
Each game with visible orders has weight one, divided among those orders.
A constant class baseline uses those weights with one game of prior mass
spread uniformly over the 70 classes. Held accuracy and negative log
likelihood in nats average game means. The leave-one-out range drops one
scorable held game at a time without refitting. Neither measure assesses
exact paths or match strength. Verify each sampled live logit vector against
the recorded challenger view and frozen checkpoint with `verify_samples`.
