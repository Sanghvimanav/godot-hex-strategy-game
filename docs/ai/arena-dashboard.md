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

## Interactive research dashboard · #138

From the repository root with Python 3.9+, run one of these commands. Open
the printed private URL locally. Use Refresh to reread evidence and Ctrl+C
to close the viewer. No games, jobs or index rebuilds run from this UI.

```sh
viewer=hex-strategy-game/tools/research_dashboard.py
screen="$(git rev-parse --git-common-dir)/arena-evidence/v1.4/screen"
python3 "$viewer" --t20 "$screen"
# Or inspect an initialized private controller root and compatible roster
python3 "$viewer" --root "$root" --roster "$roster"
```

Use repeated `--screen FOLDER` for individual [validation screens](research-league.md).
Repeat `--pair CONTROL_ID TRIAL_ID` for [matched losses](weakness-report.md).
The T20 shortcut selects eight screens and four pairs. Check 128 games,
11 new losses and the retreat decline. Open Weaknesses and choose Trial or
Control to inspect the first different orders. Scrub turns with the slider.
Positions precede orders. Some controller recordings contain only orders.

Live Arena shows verified receipts on refresh. The [controller](research-controller.md)
journal is authoritative. A missing, stale or unreadable SQLite index falls
back to the journal. Rebuild separately with the controller's `rebuild`
command. Restore missing evidence before refreshing. Unavailable runs do
not contribute to league totals. A missing pair disables paired analysis.
Development and archive views are separate. Human and sealed evidence
are excluded. All comparisons are diagnostic. The strongest research slot
is provisional and does not establish a weighted winner.

Use trusted private local inputs only. The loopback server uses a random
URL per launch. Keep the URL private. Replay frames stay local and are
excluded from **Export summary**, as are file paths, reasons and raw traces.
Treat the summary as local research data. The original static HTML report
above still contains absolute paths.

```sh
T20_SCREEN="$screen" python3 -m unittest ml.tests.test_research_dashboard
```

Omit the environment variable to skip the optional archive test. The
viewer test binds an ephemeral loopback port.
