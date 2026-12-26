# Separate research decisions from Arena execution

Codex selects hypotheses and interprets results, a local Python controller enforces budgets and coordinates recovery, and Godot runs the games. This lets simulations proceed between agent check-ins while keeping the game rules authoritative.

Versioned Experiment records remain the source of truth. Persist queue transitions outside the rebuildable SQLite index so rebuilding the dashboard cannot lose pending work or launch duplicate games.
