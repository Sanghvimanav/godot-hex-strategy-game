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
