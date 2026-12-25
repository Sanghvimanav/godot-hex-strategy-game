# Review an offline mistake · #122

In ordinary Default with Offline AI enabled, play through Execute Turn.
Open **Review AI** after the animation, select a resolved turn, optionally
write a note and choose **Save mistake**. **Replay saved decision** reads
the selected file and compares both sets of AI orders exactly. The file
selector also works from another offline battle. Select a turn again
to return to the current match after replay.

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
checkouts fingerprint the AI, simulation, core, actions and unit definitions.
Bump the compatibility revision for incompatible packaged builds.

Run `tests/run_mistake_review.sh` from the imported project with GODOT set
to Godot 4.6. The isolated scene checks planning and reveal, panel bounds,
a real turn with a note and a stage-two replay, changed orders and revision,
then injects fog and fallback fixtures on the resolution signal and opens
a second battle. On macOS Godot 4.6, both recorded decisions matched,
the altered record diverged and the unavailable build produced a warning.
