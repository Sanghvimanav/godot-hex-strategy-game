# AI checks

Use Git, Godot 4.6 and Python 3.11 on macOS or Linux. From the repository
root, create a virtual environment outside the worktree or reuse an existing
one. Install the dependencies once.

```sh
python3.11 -m venv "$HOME/.venvs/strategy-game"
export PYTHON="$HOME/.venvs/strategy-game/bin/python"
"$PYTHON" -m pip install -r ml/requirements.txt
scripts/ai doctor
scripts/ai test
scripts/ai test --integration
```

The launcher checks `PYTHON`, then `.venv/bin/python`, then `python3.11` on
PATH. Set `GODOT` to an executable if `godot` on PATH and the standard
`/Applications/Godot.app` are unavailable. Doctor checks the versions and
imports PyTorch.

Both test modes import the project first, run the headless Godot suite and
run verbose Python discovery in `ml/tests`. By default,
[the launcher](../../hex-strategy-game/tools/ai_cli.py) removes `GODOT`
from the Python test environment even if you set it in your shell.
Python tests that require `GODOT` skip. With `--integration`, the launcher
passes the resolved Godot executable in `GODOT` so those tests can run.

For example, the default Python run skips
[`SpatialReplayTest.test_hidden_moves_do_not_change_replayed_inputs_or_live_decisions`](../../ml/tests/test_spatial_observation.py).
With `--integration`, this public test checks that different hidden enemy
moves leave replayed inputs and live decisions unchanged.

In both modes, tests that need the private T20 screen skip if `T20_SCREEN`
is unset. Tests that need private human Arena recordings skip if
`ARENA_PLAYTESTS` is unset.

Integration plays the same tiny mirrored fixture twice in temporary
workspaces using committed HEAD. Commit local changes before relying on
that result. Godot Tests runs the mirrored fixture on relevant changes.
It needs no private data or PyTorch.

See [read-only research status](research-status.md) for the controller and dashboard snapshot.

## Require Godot learning tests

Value Model Tests runs this check on every pull request after Python discovery.
From the repository root with the Python environment above and Godot 4.6 on
PATH, run

```sh
"$PYTHON" -m scripts.check_godot_learning
```

Set `GODOT` to override the executable. The runner resolves and exports it,
adds its directory to PATH and imports the project headlessly before loading
`test_proposal_e05`, `test_proposal_comparison`, `test_phase1_demos`, `test_c0_value`
and `test_c0_reply`.
These modules use public and synthetic fixtures, including temporary snapshots.
They need no private demonstrations. The verbose output lists tests and totals.
A missing executable, failed import, skip, failure or missing required case
fails the check. Keep `REQUIRED` in `scripts/check_godot_learning.py` current
when adding or renaming Godot cases.

## Audit the stopped pilot

Run `scripts/ai experiment audit` with the private #140 archive available
under `arena-evidence/v1.4a/pilot140/queue` in the shared Git directory,
or pass the stopped queue directory as the final argument. The command
copies the archive into a private temporary directory, rejects symlinks,
checks all receipts and compares the result with [the index](pilot140/audit.json)
before printing JSON. It never resumes the queue. Keep the archive outside
the worktree and leave the campaign stopped.

## Check an experiment

Run [the offline preflight](preflight.md) with `scripts/ai experiment validate PLAN`.
The integration suite and relevant Godot Tests runs cover this CLI alongside the mirrored fixture.

## Verify a local Arena recording

After importing the project, run one of the following from the repository root.
Supply a private recording or explicitly select a directory containing session
folders. `--all` also accepts `ARENA_PLAYTESTS` in place of `--root`.

```sh
scripts/ai replay verify /private/session/trace.json
scripts/ai replay verify --all --root /private/arena_playtests
scripts/ai replay compare /private/session/trace.json --challenger balanced
GODOT=godot python3.11 -m unittest -v ml.tests.test_replay_verify
```

Discovery sorts all `trace.json` paths recursively. Match numbers follow that
order. Keep inputs, logs and summaries private and outside Git. These are
development diagnostics only. Never use them for training or qualification.

Verification requires every match to pass. The report separates ReplayV1 board
and result checks, ordered original decisions, observed orders and confirmed
losses, and work and timing limits. `first` gives the one-based turn and seat
of the first issue. `joint` marks a shared state boundary. Empty discovery,
worker errors, partial output and unverifiable decisions all exit nonzero.

New source-checkout recordings bind the engine and policy source digest, seat,
effective settings and pre-turn observation. Confirmed losses use the pre-turn
view even when a spotter dies. Current handwritten Arena seats remember sightings
and do not consume a separate loss signal. This tool never supplies hidden
casualties to the planner. Missing revisions and unsupported policies, including
Sentinel on checkouts without it, cannot establish exact decisions. Legacy
terminal results can still be checked at match level.

Ordinary handwritten decisions have no deadline. Preview verification replays
the delivered rest, narrow or full stage and checks its recorded completion and
submission timing. Root matrix cells and selective continuations are counted
separately for the delivered stage. This does not estimate work on discarded
stages or reproduce wall-clock scheduling. A live-options substitution cannot
establish the original search decision.

Comparison preserves exact verdicts and independently follows the specified
handwritten Arena profile from the opening. Different legal decisions are
allowed. The branch ends at a terminal state, the recording boundary or the
first incompatible human order. An incompatible continuation is a diagnostic
stop and gives no match result.

See [supervised comparisons](supervised.md) for pinned local development previews and reports.
