# AGENTS.md

## Cursor Cloud specific instructions

### Project Overview

This is a **Godot 4.6 hex strategy game** (`hex-strategy-game/`).

### AI Work: Start Here

- Inspect [read-only research status](docs/ai/research-status.md) with `python3 hex-strategy-game/tools/research_controller.py --root "$root" status --overview` using the existing private root.
- Follow the [AI checks guide](docs/ai/checks.md) for setup, local tests and the private pilot audit.
- For parallel AI work, follow the [wave procedure](docs/agents/ai-wave.md).
- For milestones and ticket dependencies, see the [implementation plan](docs/ai/implementation-plan.md). Read the [glossary](CONTEXT.md) and relevant [decisions](docs/adr/) before changing a domain contract.
- For research automation, read the [V1.4A design](docs/ai/v14a-spec.md), [operating limits](docs/experiments/agent-operations.md), [controller guide](docs/ai/research-controller.md) and [pilot findings](docs/ai/pilot-trace.md). The [campaign protocol](docs/ai/research-campaign.md) requires separate activation. Keep human traces and sealed evidence private.

- Read the root `AI_ROADMAP.md` before changing gameplay AI, search, self-play, value-model training, benchmarks, or arena evaluation. It is the strategic source of truth for what the AI is trying to achieve and how improvements are measured.
- The canonical gameplay AI entry point is `hex-strategy-game/src/battle/ai/gameplay_ai.gd`. Keep gameplay callers routed through it rather than creating parallel AI entry points.
- The handwritten evaluator is the current default/champion. Neural leaf evaluation is explicit opt-in, fail-closed when its runtime/checkpoint is unavailable, and should be compared against handwritten evaluation at the **same search budget** before promotion.
- Treat the curated counterfactual suite as a small tactical regression guardrail, not as the primary definition of good strategy. Arena strength, self-play outcomes, and held-out value-model performance are the primary evolving-game measurements.
- Keep training seeds separate from frozen arena evaluation seeds so training changes cannot leak into the evaluation set.
- **CI policy:** `Godot Tests` and `Value Model Tests` are normal PR checks. `AI Arena` is the expensive gameplay/value-model check and must stay path-filtered to changes that can affect arena behavior; do not broaden it for offline data export, CI-only, docs, or other non-gameplay changes. The full `Value Model Experiment` is intentionally manual/opt-in (`workflow_dispatch`) and should be run for report-card/promotion work rather than every small PR.
- For the latest implementation state, inspect the newest relevant `ai/*` PRs and their CI in addition to `AI_ROADMAP.md`. Do not infer current AI status from `hex-strategy-game/README.md`; that file is historical prototype context.

### Running the Game

- **GUI mode**: `cd hex-strategy-game && DISPLAY=:1 godot --path .`
- The game launches to a main menu with "Host server", "Join game", and "Single player" options.

### Running Tests

- From repo root: `cd hex-strategy-game && godot --headless --path . res://tests/test_runner.tscn`
- Or use: `hex-strategy-game/tests/run_tests.sh`
- All test suites run headlessly. See `hex-strategy-game/tests/README.md` for details.
- **Headless LLM planning pipeline** (snapshots + metrics, no API): `cd hex-strategy-game && ./tools/run_headless_planning_pipeline.sh -- --scenario=drill_llm_vs_llm_scouts_zergling --out=user://my_run`. User args must follow `--`; Godot exposes them via `OS.get_cmdline_user_args()`. Writes `snapshot_turn_*_<group>.json` and `summary.json` under `--out`.
- **PR requirement:** before creating a PR or pushing rework, run the full local suite unless the trusted [documentation check](docs/agents/factory.md#mac-runner) reports `docs` for the exact base and final commit. In that case run focused documentation checks and any explicit ticket requirements. Both named CI checks remain required.

### New Units / Abilities: Debug Scenario Requirement

- When adding a new unit or a new gameplay ability, also add a dedicated scenario in `src/global/scenarios.gd` for fast manual verification.
- The scenario should be named clearly (for example, `*_debug`) and include only the minimum units needed to validate the feature.
- Prefer deterministic setup for GUI checks by placing units adjacent and using explicit unit overrides (for example starting `health` / `energy`) so the feature can be validated in one turn.
- Add or update automated tests that assert the debug scenario exists and includes the expected unit setup.

### Critical Setup Gotcha

Godot 4 requires a **project import** before the first headless run. Without it, global `class_name` types (e.g. `Unit`, `TurnExecutionCore`, `ServerTurnExecutor`) are not registered, causing widespread `Parse Error` failures. Run this once after cloning or after the `.godot/` directory is deleted:

```bash
cd hex-strategy-game && godot --headless --import
```

The update script handles this automatically, but be aware if you ever clear the `.godot/` cache.

### Language checks

Godot checks GDScript during import and tests. Python covers training, evaluation and research automation in `ml/` and `hex-strategy-game/tools/`. From the repository root, run `python3 -m unittest discover -s ml/tests -v` using Python 3.11 with CPU PyTorch as in [CI](.github/workflows/value-model-tests.yml).

## Agent skills

### Issue tracker

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all operations. See `docs/agents/issue-tracker.md`.

### Domain docs

This is a single-context repository. See `docs/agents/domain.md`.
