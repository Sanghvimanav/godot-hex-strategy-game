# Local research league (#135)

Run with Python 3.9+ from the repository root. A call without games checks
the [roster](research-league.json), prints its SHA-256 and leaves the board
empty. Freeze the roster, source pool, opening list, candidate revisions and
work limits in the Experiment plan before play. Keep the JSON output private.
No command here starts games or assesses promotion.

```sh
tool=hex-strategy-game/tools/research_league.py
python3 "$tool"
python3 "$tool" --screen "$screen/exp-t20-balanced-control" \
  --screen "$screen/exp-t20-balanced-selective"
python3 "$tool" --roster "$roster" --root "$root" --experiment "$id"
python3 -m unittest ml.tests.test_research_league
```

Use repeated `--screen` arguments for completed local [T20](t20.md) run
folders, with their sibling records directory. This requires the original
private traces. The loader checks registered validation datasets, recorded
starting states, Arena comparisons and T20 file digests. Other local screens
on registered validation openings use Arena record and trace consistency
checks without a published digest. For [controller](research-controller.md)
development results, repeat `--experiment` with explicit IDs in one private
root and use a roster pinned to that control revision. The CLI verifies each
completed report and replay. The league and weakness report reject conduct
violations recorded on the experiment, game, trace or any turn. Validation
screens require a nonempty starting state, consistent survivors and matching
capture evidence and trace termination reasons where recorded. Historical
T20 traces omit the reason on the trace itself. Keep pools and rules revisions separate. The
Python function `leaderboard(roster, reports)` expects already verified
reports. Use the CLI for files. Rebuilding reads canonical evidence directly,
independent of the disposable controller index.

## Roster and gaps

Each opponent runs at the roster's rules SHA, which also pins the opponent
code in both supported formats. Candidate identities include their own code
SHA. Effective settings identify profiles across display names and omitted
or false flags. A duplicate opponent or experiment invalidates the input.
Reusing a candidate as an opponent for a self-play diagnostic adds no second
opponent slot. The [original](original-opponent.md) is a separate pinned
reference. Its Balanced profile aliases the champion only at that exact
revision, with no extra weight. Until compatible evidence exists, older
versions stay on separate boards.

The example reconstructs the T20 screen retrospectively. Balanced takes
30%. Selective depth occupies the 20% strongest research slot provisionally
because it led the [T11](t11.md) screen. It failed that screen's criteria
and lost ground in T20. Its strength remains unproven. Predictive fire,
retreat punish and rush share 25%. The historical Fast configuration takes
15% and the experimental 4×8 breadth reference takes 10%. These last two
are configurations on the roster revision. Earlier results do not transfer.
T20 lacks games against Selective, Fast and breadth, so it yields no combined
rating. Champion qualification and independent human evidence always remain
separate and unassessed.

## Reading the output

- Category and opponent summaries pool observed games. Match score averages
  1/½/0 over terminal wins, draws and losses. The sensitivity score also
  includes each turn limit as zero. Missing observations give null scores.
- The research score divides each category weight equally by opponent,
  declared family and faction, then uses each cell's resolved match score.
  Missing cells block both weighted scores. Cells with caps only block the
  resolved score. Scores sort descending, with incomplete rows last.
- Elo differences use 400 log10(p / (1 − p)), clipped at ±800 for display.
  The descriptive 95% interval transforms a weighted Hoeffding bound, with
  radius sqrt(log(40) × sum of squared opening weights / 2). Combine all
  contributions from the same seed across opponents, seats and repeats
  before squaring. This assumes independent openings and conditions on the
  observed resolution pattern. Fewer than two contributing openings give
  no interval. Repeated selection on inspected openings can bias estimates.
- Comparisons subtract left from right on shared opponent/opening pairs.
  Average repeats per faction within each arm. A faction contributes a
  resolved delta only when both arms resolved that seat at least once.
  `unmatched_resolved_seats` counts seats resolved in just one arm on
  shared openings. Average eligible faction deltas within each opening,
  then average contributing openings equally. The caps-as-losses delta
  includes both seats on every shared opening. Check unequal work limits and unmatched pairs before
  interpreting differences. T20's Selective arm allows extra continuation
  work. Its caps-as-losses delta against retreat punish is −0.1875.
