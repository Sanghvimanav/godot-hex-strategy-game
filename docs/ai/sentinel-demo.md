# Play Sentinel locally · #128

Open the [V1 Tactical macOS app](https://github.com/Sanghvimanav/godot-hex-strategy-game/releases/tag/v1.0.0) or run the project with Godot 4.6. The [creator review](t22.md)
records the decision to make Sentinel the local default and the open
competitive risks. Older exported builds retain their original pickers.

1. Open **Single player → Default (Marine, Scout, Mage vs Zergling)**. Leave **Offline AI** on, choose either faction and press **Start Battle**. Sentinel uses Expert with a five-second limit. Default uses elimination.
2. Give each unit orders. Allow five seconds before Execute for the full planning window. Try executing immediately on another turn. Early submission uses completed refinement, the completed root search or legal rests if neither finished. A plan incompatible with live options also falls back to rests.
3. After reveal, use **Review AI** to inspect resolved decisions. Fog-sensitive reports stay locked until match end. [Save mistake and Replay saved decision](mistake-review.md) are local diagnostics. Keep reports, notes and traces private and out of evaluation and training.
4. For a comparison with the same time limit, start a new Default game as the same faction and choose **Balanced → Expert**. Try the same opening. Choose **Balanced → Normal** for the previous 500 ms setting or disable **Offline AI** to opt out.
5. For Command defense, open **Arena Playtest**. **Handwritten → Vanguard Sentinel** is preselected. Select **Balanced** to compare or **Fast** to restore the former Arena preset. Arena runs search synchronously without the offline publication deadline.

## Historical build identity for #157

The [frozen policy](sentinel-freeze.md) is `e3090005f6d838e31d9dbb7f00b474f67f7323a9`. The earlier opt-in prototype at `f313279` lacked the current launch and replay identity checks. The integration on `6f19c34` retains the existing picker, Arena HUD, current playback fixes and research limits. The original opt-in walkthrough used integrated code `df6a3b3f041080deeb743d272186ed75b1ff7fb8`. Run `git rev-parse HEAD HEAD:hex-strategy-game/src` before import. That revision’s source tree was `91b08b32cd6521cc22464d6d9d04b2d17fb7d270`. Record any later integration SHA and source changes separately before screening.

Offline reports and development fixtures identify the frozen policy separately from `offline_expert` delivery. Offline reports additionally bind local source compatibility and engine version. Save fresh decisions after a code change. The replay checks identity, settings, stage, publication time and work against the reproduced decision. It cannot authenticate a device clock. Arena retains synchronous handwritten delivery (`arena_synchronous`), a 4,500 ms refinement cutoff and a zero preview budget. It has no hard publication cutoff. Sentinel Arena traces stay diagnostic and emit no training examples.

Both seats use the frozen handwritten Sentinel settings. Offline Expert and the explicit development Challenger now publish only complete stages within five seconds of decision start. Refinement still checks the 4.5-second limit. Early submission or expiry can change the delivered orders. Stage 1 retains the complete root if refinement arrives late. Stage 0 supplies legal rests. Review AI labels the root scores and identifies any change of winner in stage 2.

Default uses elimination. [Development play](full-game-dev.md) keeps `development_full_game`, `dev-v1` and `economy_elimination_v1` with its existing cap. Arena retains its explicit choices and Command rules. Record the build and delivery mode separately from these fixture identities. No screening is authorized by this walkthrough.
