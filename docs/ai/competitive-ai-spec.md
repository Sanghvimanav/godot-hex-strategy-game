# Competitive AI · program specification

[Published program specification](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/101) · [Delivery plan and GitHub tickets](implementation-plan.md) · [Roadmap](../../AI_ROADMAP.md) · [Glossary](../../CONTEXT.md)

## Problem statement

A player can repeatedly punish an opponent that fails to anticipate fire on its next destination. In six familiar games after the tutorial, humans won on both sides of all three openings. The AI lost five by elimination. Doubling the enemy replies from four to eight saved it on two of those last turns in isolation. It still lost the other three. The sample identifies a failure worth fixing but cannot estimate strength against experienced players. [Assessment and replay method](human-competition-assessment.md)

Arena improvements also need to reach ordinary offline play. Players need a legal, timely opponent that has exactly the information available to their side. Developers need to distinguish bad proposals, missing replies, scoring errors, and insufficient foresight.

## Solution

Build a fair local opponent capable of discovering winning strategies through simulation, learned guidance and diverse opposition. Give Sentinel one qualification attempt as an opt-in Expert opponent. Keep Balanced as competitive champion and preserve ordinary defaults and Arena choices. V1 can conclude without promotion. Establish parity with experienced humans through separate human matches. Pursue stronger play and strategy discovery as subsequent goals. Preserve distinct decisions for experimental inclusion, promotion to default and release.

## User stories

1. As a player, I want an offline opponent without a key, Python installation or service dependency.
2. As a player, I want to enter orders while the opponent thinks and submit early without waiting for its full budget.
3. As a player, I want both sides to lock orders without seeing the other's choices.
4. As a player, I want the AI to remember sightings while respecting fog and resetting between matches.
5. As a player, I want a coordinated opponent that can cover escapes, sacrifice units and win through objectives.
6. As a player, I want selectable difficulty and varied styles without hidden advantages.
7. As a player, I want to flag a surprising decision and inspect its evidence after reveal.
8. As a tester, I want to replay a failure against the original and current opponents.
9. As a designer, I want dominant strategies reported with attempted counters while I retain control of balance.
10. As a researcher, I want to isolate reply selection from own proposals, ranking and simulation cost.
11. As a researcher, I want to train on separate demonstrations, synthetic drills and self-play while keeping independent tests sealed.
12. As a researcher, I want competing policies tested across opponents, factions, maps and compute budgets.
13. As a researcher, I want to see costs, progress, uncertainty, failures and replay evidence in a local dashboard.
14. As the owner, I want autonomous research to stop at approved limits and leave inconclusive findings visible.
15. As the owner, I want to review a frozen candidate and its evidence before changing the default or releasing a milestone.

## Implementation decisions

The table consolidates all 52 interview decisions. The question numbers identify their origin. The delivery plan sets the order of work.

| Decisions | Accepted direction | First scope |
|---|---|---|
| Q1–4 | Experienced-player parity first, long-term strategy discovery. Hybrid learning and simulation. Test transfer beyond Micro Arena. Optimize competitive play for winning and assess fun separately. | V1 through V5 |
| Q5–7 | Local gameplay with 100 ms, 500 ms, 2 s and 5 s targets. Accept early submission. Keep demonstrations, diagnostic games and independent human games separate. | V1 |
| Q8–10 | Let strategy guide coordinated orders. Test selective continuation before simultaneous-order Monte Carlo tree search. Compare likely outcomes and punishing replies. | V1–V2 |
| Q11–13 | Use replayable strategic mixtures when justified. Adapt only within a match. Learn plan proposals, reply predictions and values, prioritizing the first two. | V3–V4 |
| Q14–16 | Maintain a diverse opponent league. Surface possible balance exploits for review. Continue research while evidence, budget and authority permit. | V1 controls, V4–V5 expansion |
| Q17–21 | Overlap duels, Micro Arena, mixed armies, command objectives, economy, full games and adversarial cases. Mix generated situations with eligible replay mistakes. Use final outcomes as the primary reward. Restrict privileged information to offline teaching. Profile before native optimization. | V1 closeout for throughput and training data safety. After checks and bounded training approval, test V3 proposals and ranking separately alongside V2 strategic search. Continuous self-play stays in V3. |
| Q22–24 | USD 25 monthly incremental ceiling. Prefer included resources. Evaluate justified follow-ups after results and check nightly for open questions. Isolate experiments. Human control over rules, standards, major architecture changes, spending and promotion. | V1.4 bounded experimentation, V5 strategy discovery |
| Q25–28 | Track ratings with uncertainty, matchup results and replay evidence. Use full-game promotion criteria. Measure beginner, experienced and strongest available human cohorts separately, including repeat games. Report cost, failures, discoveries and next steps. | V1 evidence, later human studies |
| Q29–31 | Start with a shared player-relative model, hex-aware spatial features and attention over entities. Include unit capabilities and identity. Compare against the current CNN and graph alternatives. | V3 |
| Q32–35 | Refine interacting orders, compare simultaneous plan matrices and model plausible hidden positions from sightings. Keep explicit match history and test learned short-term memory. | V1 fair state, V2–V4 reasoning |
| Q36–38 | One interruptible planner across play and evaluation, with scripted exceptions. CPU-compatible local deployment. Compare exported models and native runtimes. Handwritten fallback in play, explicit failure for unavailable models in official tests. | V1 engine, V3 export |
| Q39–41 | Separate development, validation, sealed confirmation and human evaluation. Confirm frozen candidates across independent opening pairs. Derive the dashboard from Experiment records. | V1 |
| Q42–44 | Start with approximately 70% engineering effort on strength and 30% on infrastructure. Evaluate the handwritten tactical candidate first. Advance by demonstrated capabilities through five generations. | All |
| Q45–47 | Capture reported mistakes locally. Inspect actual calculations after reveal. Preserve the original opponent and historical champions with explicit rules compatibility. | V1 |
| Q48–50 | Predeclare experiment limits, record inconclusive results, apply safeguards and start with a small local dashboard. | V1 |
| Q51–52 | Use GitHub issues, reviewable dependencies and milestone-driven autonomy. The owner retains consequential product and release decisions. | All |

## Testing decisions

| Observable behavior | Primary test boundary | Existing examples to extend |
|---|---|---|
| Same observations produce the same decision under fixed work and seed | GameplayAI from a player-visible snapshot | GameplayAI and Arena Playtest suites |
| Hidden orders never enter planning and simultaneous outcomes match the live match | Joint turn resolution and full-game rollout | Command-hex, simulation and Arena tests |
| Better counters preserve retreat, focus fire and useful objective plans | Replay the same positions under two policies | Marine spread, retreat, plan intents and opponent-response tests |
| Early submission, deadline and repeated events yield one legal turn | Play through the ordinary single-player scene and Arena | Arena Playtest and headless harness |
| Evidence stays independent and reproducible | Completed Experiment record through promotion review and dashboard | Arena history, lineage and record tests |
| Humans can compete against a frozen build without leaking test data | Blind, matched play on fresh openings | Existing Arena trace exporter and separate human protocol |

Assert outcomes, information boundaries and reproducibility. Allow strategically equivalent orders. Use exact action comparisons for replay fidelity. Test on CPU hardware and report actual work, p50, p95 and deadline misses. Keep ordinary Godot and value-model checks, preserve path-filtered Arena CI and run the full suite before implementation PRs.

## Out of scope

Backlog publication does not authorize implementation, training dispatch, paid resources, scheduled automation or promotion. V1 does not require a trained model, learned simulator, new balance rules, a complete research platform or a human-parity claim. A failed hypothesis can complete an experiment without shipping its behavior.

## Further notes

[Comparative research](competitive-ai.md) · [Experiment operations](../experiments/agent-operations.md) · [Human promotion authority](../adr/0004-human-owns-challenger-promotion.md) · [Independent evaluation](../adr/0022-sealed-promotion-evaluation.md)
