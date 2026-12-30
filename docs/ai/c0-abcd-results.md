# Frozen C0 comparisons · Phase 2

**The logistic adjustment raised the observed score from 50.0% to 66.7% against the same control.** The gain disappeared when we omitted the first Midfield opening. Six pairs leave the strength difference unresolved. The neural value model predicted late outcomes better than the faction baseline but made larger errors early. The neural value arm and its variant with learned replies both scored 45.8%. Reply ranking changed the outcome in eight games, with equal and opposite score changes by faction.

[Design #285](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/285) · [Evaluation #289](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/289)

## Frozen comparison

Both seats used Sentinel Expert, 5,000 ms per decision and separate observations before simultaneous commitment. The [retained C0 policies](phase1-e04c.md) shared 1,000 teacher rows, SGD and seed 225. The control used 200 updates with handwritten evaluation and replies. Every challenger used 1,000 updates. No evaluation game entered training.

| Arm | Nonterminal evaluation | Opponent replies |
| --- | --- | --- |
| A | Handwritten | Handwritten |
| B | Handwritten plus [L01 logistic adjustment](phase2-results.md) | Handwritten |
| C | Handwritten plus neural value adjustment | Handwritten |
| D | Same as C | Neural ranking of the existing reply pool |

A tests the longer fit against the control. B−A measures the change in score against that control when adding L01. C−B compares value models, C−A tests neural value and D−C tests reply ranking. These differences compare matched performances against the control. The challengers never played each other.

## Predictions on the original holdout

The new fits reused the [48 replay-verified reference games](phase2-results.md#shared-reference-games) from the training catalogue. The 32 Vanguard games supplied training examples. The 16 Back-line games were held out for these fits and may overlap earlier Phase 1 work. Each model used only observable inputs. The targets came from recorded outcomes or subsequent opposing orders.

### C · Position value

The [value head](../../hex-strategy-game/tools/c0_value.py) trained on frozen C0 projections for 150 full-batch AdamW updates with seed 225, learning rate 0.01 and weight decay 0.01. Binary cross-entropy targeted final seat score, with draws worth half. Excluding two training caps and one held cap left 676 training and 404 held seat-turns. Each seat-turn had equal weight, so longer games contributed more.

| Held turns | Seat-turns | Training faction mean MSE | Neural MSE |
| --- | ---: | ---: | ---: |
| 1–5 | 150 | 0.1978 | 0.2442 |
| 6–10 | 148 | 0.1991 | 0.2162 |
| 11 onward | 106 | 0.1898 | 0.1374 |
| All | 404 | 0.1962 | 0.2059 |

Lower mean squared error (MSE) is better. On the same examples L01 scored 0.1789. Neural MSE was 0.1823 for Terran and 0.2295 for Zerg, against 0.1962 for each faction baseline. Only games lasting past turn ten contributed to the last stage. Giving each of the 15 resolved games equal weight raised neural MSE to 0.2223 versus 0.1978 for the baseline. The paired difference was +0.0246 (descriptive 95% interval −0.0500 to +0.0936).

### D · Visible opposing orders

The [reply network](../../hex-strategy-game/tools/c0_reply.py) predicted action type and signed progress toward the observer’s Command in five distance bins. It used 200 Adam updates at rate 0.01 with seed 288. Capped games still supplied orders. Training included 1,500 visible orders and excluded 709 hidden ones. Held games supplied 855 visible orders and excluded 413 hidden ones. Each game contributed equally to training and evaluation, including the game with 207 visible orders.

| Held metric | Smoothed training frequencies | Neural | Neural minus baseline, 95% interval |
| --- | ---: | ---: | ---: |
| Top-class accuracy | 35.74% | 39.59% | +3.85 percentage points (+0.71 to +7.30) |
| Negative log likelihood | 2.4635 | 1.7794 | −0.6841 (−0.7692 to −0.6044) |

Omitting any single held game left an accuracy gain of 2.94–4.34 points. This measures individual visible orders. It cannot show that search anticipated a whole plan or stopped a dangerous reply. Both prediction intervals resample paired game means, keeping correlated turns together.

## Gameplay on six fresh development openings

Each arm faced the same three Deep wing and three Midfield starts with factions swapped. Wins scored one, losses zero, draws and 60-turn caps half. All intervals use 10,000 percentile bootstrap resamples with seed 225. Gameplay resamples whole opening pairs, using within-opening differences for arm comparisons. With only six openings and one policy initialization, the intervals are descriptive.

| Challenger | W–D–L–cap | Terran | Zerg | Score (95% interval) | Caps as losses (95% interval) |
| --- | --- | ---: | ---: | ---: | ---: |
| A | 5–1–5–1 | 33.3% | 66.7% | 50.0% (25.0–75.0%) | 45.8% (16.7–75.0%) |
| B | 8–0–4–0 | 33.3% | 100% | 66.7% (50.0–83.3%) | 66.7% (50.0–83.3%) |
| C | 4–3–5–0 | 50.0% | 41.7% | 45.8% (16.7–75.0%) | 45.8% (16.7–75.0%) |
| D | 5–1–6–0 | 25.0% | 66.7% | 45.8% (20.8–70.8%) | 45.8% (20.8–70.8%) |

Each entry gives challenger results as Terran / Zerg and the pair score. K marks a cap. Opening numbers apply only to this comparison.

| Opening | A | B | C | D |
| --- | --- | --- | --- | --- |
| 1 · Deep wing | L/W · 50% | L/W · 50% | L/L · 0% | W/W · 100% |
| 2 · Midfield | L/L · 0% | W/W · 100% | W/D · 75% | L/W · 50% |
| 3 · Deep wing | W/W · 100% | L/W · 50% | W/W · 100% | L/W · 50% |
| 4 · Midfield | K/L · 25% | L/W · 50% | L/L · 0% | L/L · 0% |
| 5 · Deep wing | D/W · 75% | L/W · 50% | D/W · 75% | D/L · 25% |
| 6 · Midfield | L/W · 50% | W/W · 100% | D/L · 25% | L/W · 50% |

### Matched differences

All entries are percentage points. The last column shows the range of primary differences after omitting each opening in turn. Every bootstrap interval includes zero.

| Comparison | Difference (95% interval) | Caps as losses (95% interval) | Leave one opening out |
| --- | ---: | ---: | ---: |
| B−A | +16.7 (−20.8 to +58.3) | +20.8 (−20.8 to +62.5) | 0 to +30 |
| C−B | −20.8 (−54.2 to +16.7) | −20.8 (−54.2 to +16.7) | −35 to −10 |
| C−A | −4.2 (−33.3 to +29.2) | 0 (−29.2 to +33.3) | −20 to +5 |
| D−C | 0 (−37.5 to +45.8) | 0 (−37.5 to +45.8) | −20 to +10 |

B lost ground against A on Deep wing (75.0% to 50.0%) and gained on Midfield (25.0% to 83.3%). All of the net gain came as Zerg. Excluding the cap left A at 50.0%.

We compared chosen action lists through the first divergence in each matched game. Control decisions agreed on every common prefix. Challenger decisions diverged in 11 of 12 games for B versus A and all 12 for each other comparison.

**C trailed B even when any one opening was omitted.** C diverged from B on turn one in all six Zerg games. Of C’s 153 decisions, 110 occurred through turn ten, when neural prediction error exceeded the faction baseline on held games. Early errors are a plausible concern. The holdout cannot identify which search decisions cost games.

**D’s unchanged score masks a faction split.** D sums logits for coarse order classes to rank existing replies. It introduces no new lines of play. The recorded winner changed in eight of 12 games against C’s corresponding results, including changes to or from draws. D lost 25 points as Terran and gained 25 as Zerg. Better visible-order prediction therefore coexisted with a substantial observed Terran decline on just six starts.

### Command defense and game endings

| Arm | Single capture | Simultaneous capture | Elimination | Cap | First arrival by turn 5 / later / neither |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 9 | 1 | 1 | 1 | 0 / 10 / 2 |
| B | 11 | 0 | 1 | 0 | 0 / 11 / 1 |
| C | 6 | 3 | 3 | 0 | 0 / 9 / 3 |
| D | 9 | 1 | 2 | 0 | 0 / 10 / 2 |

First arrival counts each game once when a living unit first occupied enemy Command after resolution. The earliest was turn seven. No game tested an early rush. The following counts track each occupation separately, including both sides of simultaneous captures.

| Arm | Challenger holds | Control holds | Occupant killed | Departed alive | No reply before game ended |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 5 | 6 | 0 | 0 | 2 |
| B | 7 | 4 | 0 | 0 | 5 |
| C | 7 | 5 | 0 | 1 | 2 |
| D | 5 | 6 | 0 | 0 | 4 |

The only departure was a Zerg control unit that entered Terran Command on turn nine and left alive on turn ten against C. No defender killed an occupant. Fewer concessions in B give no evidence of improved interception.

### Cost and verification

| Arm | Charged seconds | Launches including replay | Decisions per seat | Challenger p95 / max ms | Control p95 / max ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 306 | 24 | 173 | 995 / 1,234 | 949 / 1,378 |
| B | 239 | 24 | 121 | 917 / 1,236 | 1,018 / 1,472 |
| C | 291 | 24 | 153 | 954 / 1,351 | 1,129 / 1,456 |
| D | 283 | 24 | 138 | 1,139 / 1,601 | 1,025 / 1,399 |

All 48 scored games replayed successfully. Policy outputs matched reference actions and scores within tolerance. A made no value calls. B made 18,531 value evaluations with 117 checked samples. C made 19,303 with 153 checked samples and D made 22,967 with 137. D also passed reply sample verification. Neither seat interrupted search or exceeded five seconds. B played fewer turns, so elapsed time alone cannot establish a speed improvement.

The neural value and reply fits cost seven and six charged seconds respectively, with no new games. We verified the retained checkpoints and evidence manifests for the source runs and completed arms. Receipts agreed with both accounting journals. Shared and training charges describe the same work and count once. Incremental spend was zero.

### Interrupted attempts and decision

C stopped during first-pair replay because decimal values changed in transit. D passed replay but its sample verifier rejected an empty reply when stuns prevented visible orders. Both attempts were invalidated and retained for diagnosis. C consumed 56 seconds and four launches, D 61 seconds and four launches. Neither contributed scores or gameplay diagnostics.

The separately approved C and D runs preserved decimal tokens during replay and accepted verified empty replies when every visible order was blocked. The frozen policies, models and openings stayed fixed. Including both fits and both invalidated attempts, this comparison consumed 1,249 charged seconds and 104 launches. This excludes the earlier reference games and retained fits.

**Decision.** Keep the current defaults and stop before Phase 3. The logistic result depends on one opening, the neural value fit struggled early and learned reply ranking traded Terran losses for Zerg gains. Review these weaknesses before considering further training. These development comparisons cannot qualify a Challenger for promotion.
