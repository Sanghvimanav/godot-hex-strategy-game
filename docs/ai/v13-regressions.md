# Selective search regression diagnosis

## Plan

Use only T11 development evidence for Hydra Crossfire 620001 Zerg, Medic Hold
620002 Terran and Worker Screen 620004 Terran. Hypothesis — replacing
one-turn scores with one greedy forecast changes the relative value of
attacking and racing to capture. Identify the first changed orders, compare
the two choices on the same observation against common replies, then branch
from the shared world with the actual opposing commitment fixed. Cross both
orders with Balanced and selective continuation against Balanced, and
compare alternative second turns. Separate immediate decision effects
from later policy changes. Treat as diagnostic only, with no confirmation,
training, sealed games or changes to defaults or rules.

Local Godot 4.6, retained resources, USD 0 incremental. At most four
diagnostic invocations including retries, each capped at 120 seconds,
three positions, four continuations per position through the original
turn cap and up to 32 additional two-turn probes per position. Stop
on exhaustion and report incomplete evidence. Keep raw traces local.

## Results

**The first changed order matters in all three games.** Replacing just that
turn of selective search (S) with control (C) recovered the original result
every time. Both use handwritten 4×4, eight actions per unit, greedy seed 0.
Balanced plays the other side. Each column gives the policy for the indicated
turn followed by the policy for every other turn. Numbers give the terminal
turn. Draws were simultaneous captures.

| First divergence and observation SHA-256 prefix | C/C | C/S | S/C | S/S |
|---|---|---|---|---|
| Hydra Crossfire 620001 Zerg t1 · 10962574 | W5 | W8 | L7 | D7 |
| Medic Hold 620002 Terran t2 · 9af120a5 | D7 | D7 | L6 | L6 |
| Worker Screen 620004 Terran t3 · 371d159a | D5 | D5 | L5 | L5 |

The [control](t11/records/exp-t11-control.json) and
[selective](t11/records/exp-t11-s.json) replays matched all 35 archived turns
on both seats' orders and command occupancy. Each pair shared the observation,
earlier play and actual opposing commitment. Later orders were chosen afresh.
Both chosen plans were available to both arms.
We completed pruned rows offline against the same four modeled replies.
Each cell below gives the worst score C → S, then the score against just the
visible part of the actual reply C → S. The latter matched modeled reply
two in all three cases. All extensions here were predicted lethal attacks.

| Position | Plan | Worst | Actual reply on observation |
|---|---|---:|---:|
| Hydra | C | 342.05 → 342.05 | 342.05 → 342.05 |
| Hydra | S | 333.12 → 387.50 | 650 → 650 |
| Medic | C | −11.43 → −100650 | −11.43 → 42.95 |
| Medic | S | −68.79 → −68.79 | −68.79 → −68.79 |
| Worker | C | 201.67 → 52.22 | 217.69 → 217.69 |
| Worker | S | 197.88 → 255.45 | 197.88 → 453.43 |

### Worker Screen

C moves units 2 and 3 to (2,0) and (1,0). S fires at (0,0) and (−1,1).
The game turns on who reaches the commands on t4. Zerg 4 arrives either
way and holds through t5. Only C gets Terran 2 there in time.

Against modeled reply three, Zerg 4, 5 and 6 move to (−2,0), (0,0)
and (0,2). After C advances, the greedy t4 forecast sends both runners
back a step. Independently replanning from the same hypothetical board
changes the score and occupancy. Each entry gives Terran evaluation and
the side occupying an enemy command.

| Terran t4 | Greedy Zerg | Balanced Zerg |
|---|---:|---:|
| Greedy, 2 retreats to (1,0) | 52.2 neither | −245.9 Zerg |
| Balanced, 2 reaches (3,0) | 630.3 Terran | 201.7 both |

After S fires against the actual t3 reply, keeping Terran's greedy t4
orders fixed and swapping only Zerg to Balanced drops 453.4 to −94.5.
Zerg 4 advances to (−3,0) instead of doubling back. Both faults matter
to the forecast. Correcting only C's worst cell would still leave another
advance at 210 below shooting at 255.45. Test simultaneous command
approaches for **both** players before widening search.

### Medic Hold

C sends 2 and 3 to (0,0) and 4 toward (−1,0). In modeled reply one,
Zerg 5 and 6 converge on (0,0) while 8 goes to (0,−1). On t3, 8 explodes
and Terran is eliminated even when both sides replan with Balanced.
The threat is credible under those policies. In the actual reply 6
diverts to (1,−2) and 8 to (−1,−1). C then races unit 4 to a joint hold
on t6–7. S avoids the modeled wipeout by moving 2 to (−1,2), healing
and resting 4. Zerg 5 wins on t5–6. Switching to C after that decision
loses by elimination instead. Check opponent response likelihood and
safer advancing candidates before weakening the terminal penalty.

### Hydra Crossfire

Only Terran 3 is visible. C reloads 4 and 6 and moves 5 to (−1,0).
S advances 4 and 6 and fires 5 at (0,0). Against an attack or rest by 3,
the extra turn raises the firing plan's 333.12 and 342.05 to 650.
Moving 3 to (0,2) becomes its worst reply. All-reload ties on minimum
and mean, so proposal score 13 versus 0.15 selects fire. In reality
3 moves into the shot and dies. That immediate gain conceals a later
failure. Both follow-up policies send all three Zerg to (−1,0) on t2.
Under S they then move into (0,0), losing 4 and 5 on t3. Unit 6 salvages
a joint hold on t6–7. Under C after the shot, 6 arrives one turn late.
With C's original opening Zerg eliminates Terran under either policy.
No greedy extension triggered on either plan against the actual visible
reply. The evidence implicates the short horizon under fog, without
establishing which alternative continuation would have predicted the loss.

## Reproduce

Use Godot 4.6 stable 89cea1439 after import, from the project directory.
Set E to the local [T11](t11.md) evidence directory containing both
exp-t11 arms. Keep output outside the checkout.

```sh
out=$(mktemp)
godot --headless --path . res://tools/reg_probe.tscn > "$out"
python3 tools/check_reg_probe.py "$out" "$E"
```

The [probe](../../hex-strategy-game/tools/reg_probe.gd) prints CASE branches
and ROW diagnostics. It uses the search continuation helper only for offline
inspection. Second-turn replanning probes start fresh seats on the projected
board. Full branches keep each seat's own sightings. Compare [published
revisions](revision-map.md) for historical reruns. Measured on ce0113f with
the probe added locally. Four invocations included the missing-scene
negative check, an exploratory replay, a parse failure and the final
7.63-second run. The final run used 12 branches and at most 26 additional
two-turn probes per position. USD 0 incremental. These selected losses
cannot estimate match strength. Keep selective depth off.
