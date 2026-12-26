# V1.4A · Tactical Improvement Campaign

**Inactive pending explicit owner activation.** See the [supervised pilot](research-pilot.md) and [schedule simulation](research-schedule.md). The first campaign runs for seven days after activation. The [operating limits](../experiments/agent-operations.md#v14-operating-limits) apply throughout. No new training, spending or automatic promotion is part of this campaign.

## Research questions

Can the Challenger prevent avoidable command captures, recover the Terran positioning deficit, improve forecasts for both sides and retain the gains against retreat punishment? Aim for at least one independently validated Challenger and demonstrate reliable autonomous operation. Report an inconclusive or negative result honestly if no candidate qualifies.

## Before the first game

Record the observation, hypothesis, proposed change, control, frozen revision, opponent versions, opening pools, faction swaps, rules, search and latency budgets, success and failure criteria, compute limit and stopping checkpoints. Define outcome metrics and uncertainty estimates before measuring. A revised question needs a linked new plan. Preserve previous results.

## Staged comparisons

| Stage | Starting game budget | Purpose |
|---|---:|---|
| Smoke | 16–32 | Check legality, determinism and execution |
| Development | 64–128 | Diagnose failures and compare alternatives |
| Screening | 256–512 | Check opponents, factions and scenario families |
| Validation | 1,000–2,000 | Test one selected candidate on independent openings |
| Confirmation | Separately predeclared statistical design | Apply the existing promotion gate |

Calibrate these ranges against throughput and uncertainty before each plan. Respect the per-Experiment and shared daily limits. Stop weak variants only at planned checkpoints. Mark insufficient evidence inconclusive. Select a single development winner before opening fresh validation cases. Move cases used to guide changes into development. Never reuse them for independent confirmation. Keep sealed and independent human games separate under [ADR 0022](../adr/0022-sealed-promotion-evaluation.md).

## Measuring improvement

Compare the candidate and control on matched openings at equal budgets. Keep both faction assignments and repeats together when estimating uncertainty. Report the [Match score](../../CONTEXT.md#language), turn limits, resolution and sensitivity to treating turn limits as losses. Report individual opponents and balance factions and scenario families within each category.

| Opponent category | Research weight |
|---|---:|
| Production champion | 30% |
| Strongest research opponent | 20% |
| Specialists | 25% |
| Historical opponents | 15% |
| Diverse experimental opponents | 10% |

Identify duplicate policies and freeze weights before running. Keep the research score separate from direct champion qualification. Use a two-percentage-point gain as the initial worthwhile effect for general research. Allow predeclared targeted corrections and efficiency improvements. Investigate declines, deprioritize gains below two points, prioritize validation from five points and independently verify unusually large gains of ten points or more. Require uncertainty estimates before validation. Preserve the [promotion gate](../../AI_ROADMAP.md#promotion-gates).

Reject illegal actions, cheating and hidden-information leaks. Block advancement for new critical tactical failures or material latency regressions. Analyze every new loss by replay. Investigate faction or family declines over five percentage points. Document smaller matchup trade-offs alongside overall gains before retaining a candidate.

## Daily allocation

| Activity | Target | Games at full daily capacity |
|---|---:|---:|
| Known weaknesses | 40% | 4,000 |
| New strategies | 20% | 2,000 |
| Validation | 20% | 2,000 |
| Exploit discovery | 10% | 1,000 |
| Regression and performance | 10% | 1,000 |

Reallocate unused capacity to justified questions within both shared limits. Start with scripted adversaries covering command rushes, defensive play, retreat punishment, focus fire, sacrifices, bait and simultaneous order dilemmas. Introduce learned adversaries and population training in V3 and V4.

## Reporting

Track avoidable losses, coordinated eliminations, preventable captures, opponent response coverage, objective conversions, transfer to unfamiliar opponents, strength per second and weakest matchups. Use these to diagnose match results. Only independent human evidence supports claims about human competitiveness.

At the end of the week report gains, failed hypotheses, remaining weaknesses, compute consumed, operational reliability and recommended next steps. Keep validation, promotion and release decisions separate.
