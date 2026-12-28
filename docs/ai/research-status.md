# Read-only research status

Run from the integration checkout. Point `root` at an existing private controller
directory outside Git. Keep it and all output local. The browser command serves
only on loopback. Open its printed URL and refresh for a new snapshot.

```sh
python3 hex-strategy-game/tools/research_controller.py --root "$root" status --overview
python3 hex-strategy-game/tools/research_dashboard.py --root "$root"
```

Both read an atomically published journal without opening a transaction. They
never initialize a queue, schedule work, change accounting or authorize dispatch.
Plain `status` reads the full private journal state and fails on a missing journal.
The [controller guide](research-controller.md) covers explicit operator actions.

- Integration revision is this checkout's HEAD. Champion comes from the selected
  league roster. A stale SQLite index falls back to journal events.
- Last verified run uses the latest measured completion verified by the dashboard.
  Pending games count outstanding games on planned and in-progress Experiments.
  Missing evidence or invalidated attempts make this unknown. Report counts
  below describe their own roster and must never be added to the queue count.
- Controller mode, [campaign](research-campaign.md) activation and
  [check-ins](research-schedule.md) are separate. A simulated check does not
  activate a campaign. The built-in scheduler is disabled.
- Resource blockers reflect current machine sampling and the journal, including
  weekly discrepancies. On hosts without a supported power probe the source is
  unknown. A clear snapshot grants no permission. Admission still checks the
  actual request and current conditions.

## Optional private inputs

For external check-ins and decisions that the journal cannot attest, save
`operations.json` in the private root. Use the actual integration HEAD and
an offset-aware observation time. Use public-safe lowercase identifiers for
retained Challengers and open questions. Keep private notes elsewhere.

```json
{
  "version": 1,
  "observed_at": "2026-12-28T17:00:00+00:00",
  "integration_revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "retained_challengers": ["defense-v1"],
  "unanswered_questions": ["command-defense"],
  "check_ins": "paused",
  "approval_scope": "review_only"
}
```

Check-ins accept `disabled`, `paused` or `enabled`. Approval scope accepts
`none`, `review_only` or `supervised_step`. This annotation has no authority.
Future, older than 30 minutes or revision-mismatched observations are stale.

With the [#197 preview](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/197)
and [#198 supervised CLI](https://github.com/Sanghvimanav/godot-hex-strategy-game/issues/198)
available, save a read-only preview of queued arms locally. Use a trusted
private root, a pinned supervised plan and its corresponding frozen plan array.
The supervised default includes partial results. Use the same integration
checkout for export and display. Stamp both files at capture with its revision
using jq. Omit worker inventory because saved reports cannot verify live
presence or absence.

```sh
umask 077
revision=$(git rev-parse --verify HEAD)
python3 hex-strategy-game/tools/research_controller.py --root "$root" recovery-preview "$plans" |
  jq --arg revision "$revision" '. + {integration_revision: $revision}' > "$root/recovery-preview.json"
scripts/ai supervised "$plan" --root "$root" |
  jq --arg revision "$revision" '. + {integration_revision: $revision}' > "$root/supervised-report.json"
```

These files may contain sensitive plans and digests. The dashboard exposes
aggregate results. Recovery counts receipts and treats assigned outstanding
games as uncertain. A saved claim of active or missing workers is unknown.
Supervised reports distinguish verified receipts, successful arm settlements,
completion after any required finalization, and reported acceptance. A complete
report may still show a blocked gate. Neither source replaces independent
evidence checks. Regenerate after journal changes or 30 minutes.
File modification time approximates
capture time, so avoid copying or touching old reports. Missing, unsafe or
malformed inputs show as unknown.
