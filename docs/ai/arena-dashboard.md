# Local Arena dashboard · #124

From the repository root, run the following in a shell with Python 3.9 or later. Open the printed HTML path locally. Regenerate to refresh the snapshot.

```sh
report="$(mktemp -d)/arena.html"
python3 hex-strategy-game/tools/arena_dashboard.py docs/ai/t06 docs/ai/t09 docs/ai/t11 > "$report"
echo "$report"
```

Expand **Scenarios and losses** under Fast. The Zerg game on Baneling Flank ended in a command capture for Balanced. The committed T06 manifest supplies this result even without the replay. The compact T09 and T11 records lack per-game manifests in those directories.

On the measuring machine use the [local evidence](t06.md#local-evidence) to include all game rows and replay links. Keep the report local because links contain absolute filesystem paths.

```sh
catalog="$(git rev-parse --git-common-dir)/arena-evidence/v1.2"
report="$(mktemp -d)/arena.html"
python3 hex-strategy-game/tools/arena_dashboard.py "$catalog/112" "$catalog/115" "$catalog/117" > "$report"
echo "$report"
```

The December 2026 archive covers 14 completed comparisons, 210 games and USD 0 recorded incremental usage. The validation subtotal excludes other spending. Remaining funds are unknown because the catalog contains no complete monthly spending aggregate. The report counts each Experiment ID once, preferring the first visible copy. It uses the UTC measurement month and treats missing costs as unknown for the whole month. It cannot establish available funds or authorize spending. The champion is the recorded reference opponent. Repeated openings and selection runs cannot establish promotion or human parity.

The tool reads canonical `records/*.json` directly so a regenerated catalog index is unnecessary. Only registered familiar validation comparisons from the [handwritten runner](t06.md) are eligible. Other pools, unsupported formats and invalid records are omitted. Trace links require a matching local manifest, valid replay metrics and declared relative evidence paths. The line column identifies each replay in the JSONL file. No server, remote assets or database are required.

## Reproduce edge cases

```sh
empty="$(mktemp -d)"
python3 hex-strategy-game/tools/arena_dashboard.py "$empty" > "$empty/empty.html"
python3 -m unittest discover -s ml/tests -p test_arena_dashboard.py -v
```

The command tests cover the empty catalog, a completed comparison, a scenario loss, a failed game, unavailable replays, missing timing, known and unknown costs, duplicate records, escaping and restricted inputs. Synthetic cases run in temporary directories.
