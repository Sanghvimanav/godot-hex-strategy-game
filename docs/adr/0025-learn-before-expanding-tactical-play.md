# Learn to play the tactical game before adding economy

Sentinel still loses to repeatable Command threats in small games, and the creator can usually beat it. Move self-play into V2 so we can measure how quickly the opponent improves and recovers after balance changes while the tactical rules remain easy to compare. Adding production first would make it harder to tell whether the AI learned better tactics or simply fielded a stronger army.

## Consequences

Keep the main benchmark stable and test balance changes separately. Favor faster recovery when choosing between viable opponents, while retaining a demanding playing-strength target. Preserve replays and attempted counters so the same work can later help designers investigate new units and dominant strategies.

See the [delivery plan](../ai/implementation-plan.md#v2-learning) for scope and evidence. Promotion, spending and campaign activation remain separate decisions.
