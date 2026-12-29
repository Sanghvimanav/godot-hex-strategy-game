# E04-A · Generating distinct training decisions

**Try 1,000 decisions across more training openings.** In the [#260](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/260) pilot, controlled exploration added 142 distinct decisions to the 42 from ordinary play. One 60-turn game supplied 116 of the resulting 184. A large row count can reflect a long game rather than broad coverage.

## Matched comparison

At `8e38db0`, each arm played both seats from the same two fresh 3v3 Command starts, one vanguard and one back line. The [Godot worker](../../hex-strategy-game/tools/phase1_generation.gd) used fixed search work, rejecting decisions over five seconds. The reference teacher was the greedy Sentinel 4×4 root with refinement disabled. The full timed Sentinel teacher from the historical 178 rows can produce different labels.

Exploration used the same search and kept its greedy target. The existing seeded explore profile could play a different fully evaluated plan in the top three within 120 worst-case score points, with a 45% gate. It changed 67 seat orders. We exported only turns following a board divergence from the matched greedy game. The narrow arm used handwritten 2×2 search with the same observation memory and confirmed losses. Sentinel requires 4×4, so this comparison changes both tactics and width.

| Two games per arm | Seconds incl. replay | Games/hour | Distinct/hour | Terran + Zerg | Turn caps | Target agreement on shared positions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Reference | 7.00 | 1,028 | 21,585 | 21 + 21 | 0 | 42/42 |
| Explore | 10.59 | 680 | 48,950 | 72 + 72 | 1 | 10/10 |
| Narrow | 6.37 | 1,130 | 20,348 | 18 + 18 | 0 | 4/8 |

The other five games ended by Command capture. Agreement compares exact greedy teams for identical observations and legal inputs, including the shared prefix. The narrow arm completed games faster but yielded fewer distinct decisions per hour and disagreed on half of eight shared positions. Keep its examples out of the training snapshot. These two openings give little evidence about average throughput, target quality or strength.

## Verification and budget

The [comparison](../../hex-strategy-game/tools/phase1_generation.py) checked the private training reservation before launch. The allocation excluded prior training, exposed and reserved assessment geometries across board symmetries. We checked designated demonstration geometries separately. Each independent replay reconstructed both GameplayAI observers and repeated search and simulation, matching orders, inputs, board hashes and termination. Godot checked complete orders against the view and authoritative state. Python checked the observable schema and actor coverage. Only state and legal inputs enter inference.

We counted nonempty decisions once per state, inputs and greedy team. Two exploratory examples repeated the reference. No augmentation contributed. The private record `exp-phase1-e04a-8e38db0` completed on 29 December 2026 with zero failures. The retained snapshot and all 18 evidence files passed digest checks. Both ledgers agreed on **25 worker-seconds, 12 game charges** including six replay checks, and USD 0 incremental cost. Replay counts toward cost only.

At the observed all-arm rate of 184 distinct full-root examples per 25 charged seconds, generation from scratch would take roughly 24 seconds for 178, 136 seconds for 1,000, 680 seconds for 5,000 and 2,718 seconds for 20,000. These linear estimates exclude fitting and assume similar lengths and novelty. For the next pilot, predeclare fresh starts, run `compare(..., include_narrow=False)`, and check family concentration, duplicated positions, caps and held-out loss before budgeting larger tiers. Keep all traces and snapshots private.

After Godot import, run `GODOT=godot python3.11 -m unittest -v ml.tests.test_phase1_generation` for synthetic checks only.
