# Check activation before a larger comparison

Run `scripts/ai experiment validate PLAN` from the repository root with
[Python 3.11 and Godot 4.6](checks.md). Use a trusted local commit. The
probe imports a temporary archive of HEAD, ignoring uncommitted gameplay
edits. Keep the plan and JSON output together outside Git.

This example builds a supervised plan from the pilot template. It uses
a known active development opening to check the instrument. It cannot
estimate how often joint edits help in play.

```sh
umask 077
work=$(mktemp -d)
PYTHONPATH=hex-strategy-game/tools python3.11 -B - <<'PY' > "$work/plan.json"
import json, subprocess
from research_pilot import plan
sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
p = plan("exp-opening-check", [25458, 191757], "Check opening activation.", "joint_edits")
p.update(control_revision="git:" + sha, opponents=["fixed@git:" + sha])
p["record"]["frozen_conditions"].update(code_revision="git:" + sha, rules_version=sha)
print(json.dumps(p))
PY
scripts/ai experiment validate "$work/plan.json" > "$work/report.json"
cat "$work/report.json"
```

The control must have no flags. Enable exactly one of `joint_edits` or
`distinct_threats` on the challenger. Both use the same handwritten search
limits, rules and HEAD revision. The controller dry run and supervised match
checks require one local worker, a 5,000 ms decision target, no retry, zero
spend, one final stop and paired registered development seeds. Use
`balanced-seven` or `arena-v4-other-public-openings`. The import and both
probes share the smaller of 120 seconds and the plan's compute limit.

Each probe asks GameplayAI for both profiles' first orders on both seats
of every opening using Arena's validation preset and default compact map.
Two separate engine runs must produce identical traces and orders. Only
the compact report leaves the temporary directory. It includes hashes of
the canonical plan, starting states and raw evidence, plus profiles, engine,
seed, seat, simulation counts and activation details. Pruning can change
actual work within the same configured limits. No turn advances, no games
launch and no queue or campaign is opened.

| Exit | Meaning |
| --- | --- |
| 0 | At least one candidate was replaced. Inspect changed orders separately. |
| 2 | Valid evidence but no replacements. Inspect eligibility and reasons before scaling. |
| 1 | Invalid plan, engine failure, incomplete diagnostics or different reruns. |

For the inactive example use `[25458, 33377]` and `"distinct_threats"`.
For joint edits, the report shows whether search selected the new plan.
For distinct threats, it shows whether the new reply was worst for the
selected plan. Either mechanism can activate without changing orders.
Opening checks miss later opportunities. They cannot establish playing
strength or authorize dispatch. See the
[pilot replay](pilot-trace.md) for a multi-turn diagnosis.
