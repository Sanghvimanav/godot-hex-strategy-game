# Synthetic whole-model comparison (R03, #252)

Run `GODOT=godot python3.11 -m unittest -v ml.tests.test_proposal_r03`
on a clean, imported checkout with CPU PyTorch. The test builds two temporary
scripted training pairs. It passes a planned #225/#245 Experiment from
`proposal_r03.r03_plan()` and the replay-audited corpus to
`rehearse_r03(record, godot, folder, corpus)`. Changing HEAD requires a new plan.

Two distinct training decisions and two internal holdouts only check the
pipeline. A and B start at zero and use learning rate 0.25. C0 starts with
seeded weights and uses 0.1. Each takes one full-batch update. The rehearsal
checks each exported checkpoint against the ordered training IDs and corpus
digest. The six C0 flags cover occupancy, visibility and Command. Unit
condition and ability mechanics supplement them. The observation projection
rejects hidden occupants and extra inputs including tactical maps. The CPU
fixture repeats C0 with private opposing orders present and checks the
observation, proposal and submitted orders.

Inspect `arms` for fit seconds, CPU parity, completed simulations and the five
paired probes. Each probe includes the simulator verdict before and after the
change against a fixed rest reply. A switch alone cannot establish a correct
response. Movement range and energy test interception in a Command race,
friendly support tests a target swap, and defender distance and sighting age
check stable responses to a threat. These probes cannot establish responses
to other replies. Inference microseconds cover one separate untraced Godot
decode from prepared legal inputs, including model-specific encoding.
They exclude checkpoint loading, legal generation and planner search.

The two `matched` entries compare orders by faction on one exposed opening.
The rehearsal reports no game score or uncertainty. A measured comparison
requires separate activation and a new linked Experiment with fresh starts,
matched full games, grouped swaps, caps, replay references and uncertainty.
Compare complete models only. Neither these fixtures nor the 178-example
pilot can justify selection or isolate an attention or input effect.
