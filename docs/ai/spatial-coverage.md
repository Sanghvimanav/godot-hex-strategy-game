# Visible tactical coverage (#234)

Use `spatial_coverage.features(view, inputs, order, team)` with a GameplayAI
observation, ProposalInputs and one of its legal orders. Zip with `NAMES` for
inspection. Both runtimes return raw values in this order.

| Field | Meaning |
|---|---|
| legal_moves | Number of legal movement orders for this actor in inputs. Inspect their nonempty paths for the available destinations. |
| active_threats | Visible enemies able to aim at the actor. |
| possible_active_damage | Sum of their strongest direct hits in HP. |
| passive_threats | Visible enemies able to share the actor's hex at contact resolution. |
| possible_passive_damage | Sum of their strongest contact hits in HP. |
| possible_damage | Sum of each enemy's larger alternative in HP. A Marine cannot move into contact and choose to shoot in the same turn. |
| active_support | Other friendly units able to shoot onto the actor's hex. |
| passive_support | Other friendly units able to strike an enemy sharing that hex by contact. |

These are possibilities before resolving simultaneous choices. Support measures
available cover independently of the team orders already selected. An attacker
may choose another order or die before firing. Hidden units contribute no
confirmed coverage. Zero visible threats offers no assurance of safety.

For the six tactical types, fast movement precedes fast contact, then normal
movement precedes normal contact and aimed fire. A normal mover is exposed at
its origin to fast contact. Nonmovement orders leave it in place. Use observed
energy and active stun, direct min/max ranges and same-hex passive strikes
after staying or moving within reach. The Marine splash also falls in its
direct range. This approximation does not resolve secondary effects, predict
casualties or generalize to new patterns and slower phases.

After Godot import, run
`GODOT=/Applications/Godot.app/Contents/MacOS/Godot python3.11 -m unittest ml.tests.test_spatial_coverage`.
The scene records `elapsed_us` around live extraction per fixture, excluding
observation, legal generation and simulation. One local Godot 4.6 headless
check took 1,564 µs for 129 orders across seven synthetic positions.
This is an engineering check only. No gameplay budget or strength inference
follows from it.
