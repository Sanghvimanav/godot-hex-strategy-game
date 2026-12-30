# Preserve each player’s view in replay

Filtering a whole turn by starting or ending visibility can hide witnessed actions or disclose unseen deaths. Use the same player view for live play and ordinary replay, filtering new turn records before display or transmission according to what the player could observe at the time. Omniscient viewing requires separate authorization.

## Consequences

The existing multiplayer broadcasts of submitted orders and full game state need a separate privacy milestone. Filtering the new turn records alone leaves those disclosures in place.

Show movement only where the player can see it. A unit appears or disappears at the visibility boundary without revealing a hidden origin or destination. When an unseen attacker hits a visible target, show the impact and its consequences without identifying or locating the attacker through text, projectiles, directional sound or camera movement.

Prepare the player view before playback. Animation, summaries and player-facing replay history consume that same view, including filtered starting and ending states. Reserve the complete turn result for authorized match operations and verification.
