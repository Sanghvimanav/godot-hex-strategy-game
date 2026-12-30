# Resolve each played turn once

Recalculating hits from animated positions can change who appears to die, and resolving Arena orders twice can make match history disagree with the board. Resolve submitted orders once and use that turn result for match adjudication, history, live play and replay. Preserve individual hits and combined phase outcomes so animation order cannot assign a killing blow or change HP.

## Consequences

The resolver owns movement, targeting, damage, healing, deaths, effects and spawning. Presentation controls timing and visuals. AI search may simulate hypothetical turns, and deterministic replay verification may independently resolve recorded orders to check the result.

Keep submitted orders and cancellation reasons distinct from executed actions. Record misses, ineffective heals and triggered passives, omitting automatic checks that never trigger. Present simultaneous actions together and apply their combined outcome once, so an early animation cannot briefly kill a unit that survives the phase.
