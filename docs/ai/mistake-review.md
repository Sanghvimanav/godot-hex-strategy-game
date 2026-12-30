# Review an offline mistake · #122

In ordinary Default with Offline AI enabled, play through Execute Turn.
Open **Review AI** after the animation, select a resolved turn, optionally
write a note and choose **Save mistake**. **Replay saved decision** reads
the selected file and compares both sets of AI orders exactly. The file
selector also works from another [offline battle](offline-match.md). Saved replays are read-only. Use **Back to Turn N**
to return to the selected turn and edit its note.

**Flag mistake** marks a fog-sensitive turn in memory. An unseen starting
cell, path, target, tile resource or private opponent inventory defers
inspection and writing the file until game over. Finish the match before
leaving to retain those flags. The final turn remains reviewable. The
post-turn board uses the human's visibility. The report records the
AI's observation and history, separate from the submitted orders.

JSON in `user://mistakes/` stays local. These diagnostic records are
ineligible for training or fresh evaluation and never enter Arena export.
Default uses a fixed deployment. The saved seed is the decision seed.
Replay uses the recorded stage's actual search settings without timing
the search again. Stage zero regenerates legal Rest orders. A mismatched
engine or opponent revision requires the original build. Development
checkouts fingerprint the AI, simulation, core, actions, hex grid and unit definitions.
Bump the compatibility revision for incompatible packaged builds.

Run `tests/run_mistake_review.sh` from the imported project with GODOT set
to Godot 4.6. The isolated scene checks planning and reveal, panel bounds,
a real turn with a note and a stage-two replay, changed orders and revision,
then injects fog and fallback fixtures on the resolution signal and opens
a second battle. On macOS Godot 4.6, both recorded decisions matched,
the altered record diverged and the unavailable build produced a warning.

## Inspect a resolved decision · #123

Play Terran on Default with Offline AI set to **Balanced → Normal**. Rest all
three units, wait at least half a second for planning, then execute.
Choose **Review AI** and scroll past the submitted orders and visible
post-turn positions and health to see the predictions. Each plan lists
the most damaging reply by evaluation among those tested. The AI knows
only its own view. Even a complete row covers only the sampled replies.

On Godot 4.6 the isolated scene above recorded 13 simulations at stage 2.
The Zergling chose Fast Move to (-2, 1), scoring −313.64 in the worst
case across four replies. Rest was pruned after one reply scored −394.44.
Its full average is unavailable. In play the Terrans rested, the Zergling
arrived with 3 HP and the match continued. [The script](../../hex-strategy-game/tests/run_mistake_review.sh) prints the actual
panel text. An early submission may produce a smaller search or Rest
without scores.

The scene also checks a terminal result and a previous hidden turn,
missing diagnostics, fallback, and a second battle with a saved library.
A unit state outside the player's planning view, an older sighting or
private inventory defers inspection and saving until the match ends.
