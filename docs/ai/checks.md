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
run verbose Python discovery. The default skips the mirrored fixture even
when `GODOT` is set. Integration additionally plays the same tiny mirrored
fixture twice in temporary workspaces using committed HEAD. Commit local
changes before relying on that result. Python reports skips for missing
private T20 and human recordings in both modes. Godot Tests runs the
mirrored fixture on relevant changes. It needs no private data or PyTorch.

See [read-only research status](research-status.md) for the controller and dashboard snapshot.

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
