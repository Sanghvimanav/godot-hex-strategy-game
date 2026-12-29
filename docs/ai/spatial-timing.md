# Command timing (#235)

Zip `NAMES` with `spatial_timing.features(view, inputs, order, team)` in
Python or Godot. Use a GameplayAI observation, ProposalInputs and one legal
order. The ten raw values count complete turns from the observed boundary.
Zero means already there, one means this turn, −1 means impossible under the
assumptions below and −2 means no observed source or target.

The first five fields apply to the actor committing to this order. The next
five use the independently earliest times across visible enemies free to
choose from this turn. Different enemies or sequences may supply each minimum.
The decoder's teammate choices are ignored. Hidden units, inferred locations,
future orders and outcomes never enter these calculations.

| Suffix | Earliest event |
|---|---|
| arrival | Occupy the opposing Command. Leaving it requires returning. |
| hold | Finish another full turn there with that same unit alive. Sharing with a defender is allowed. |
| ready | Have energy and a turn available for a damaging ability or resupply, including use now or automatic contact. |
| attack | Directly attack any opposing unit's current cell, assuming stationary targets. |
| intercept | Directly attack one's own Command, even if empty. Compare with the opponent's hold deadline. |

For the six tactical types, assume clear shortest paths, free movement up to
observed speed, no outside support, active stun expiring normally, and enough
room to step back to minimum range. Reload, movement and aimed attacks each
use separate turns. Passive contact follows the unit's movement phase. Ignore
splash, competing fire, new effects and casualties. These bounds describe
opportunities. Firing early at an empty Command can miss, a hit may fail to
kill, and a dead or replaced holder cannot finish its hold. Only the simulator
determines capture and simultaneous outcomes. Extraction scans observed
actions and target cells per unit without simulation.

After Godot import run
`GODOT=$(which godot) python3.11 -m unittest ml.tests.test_spatial_timing`.
The synthetic reply pair gives a one-health Scout two shots. A Shardling
already on Command requires an immediate shot to salvage a draw. Starting
one step away gives the Scout time to kill the incoming Hydralisk first,
then shoot the Shardling on the hold turn. These outcomes apply to the
scripted legal replies only.
