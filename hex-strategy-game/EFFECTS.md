# Unit effects

The [turn resolver](src/battle/turn_execution_core.gd) owns the effects on each unit in match state. Each entry contains a string `kind`, a remaining `duration` in turns, a `params` dictionary and an optional `pending_first_tick` flag.

- **Stun** blocks actions while active. A Hydralisk hit sets `pending_first_tick` so the target can finish its orders this turn. The first end-of-turn checkpoint activates the stun without decrementing its duration. A one-turn stun expires at the end of the following turn.
- **HealOverTime** contributes `params.heal_per_turn` each active tick. HP is capped at the unit's maximum.
- **MovementBuff** exposes the sum of `params.move_bonus` through `Unit.get_move_range_bonus()`. Move generation does not currently use this bonus.

## Add an effect

1. Follow the [ability guide](../docs/turn-resolution.md#add-an-ability). Define application and ticking in the resolver. Preserve the same outcomes with detailed recording disabled.
2. Use `TurnResult.record_effect` to record application, activation, ticking and expiry where relevant. Link healing with `record_effect_heal` and include before and after effects in the unit change.
3. Project permitted parameters through [PlayerTurnView](src/battle/player_turn_view.gd). Add the display kind and decoding in [UnitEffect](src/unit/effect.gd) and update [Unit](src/unit/unit.gd) for UI and planning. Live play, replay and resync all read recorded state. They never advance a duration.
4. Test the application turn, the next planning state and expiry. Check replay and snapshot restoration preserve the activation flag.
