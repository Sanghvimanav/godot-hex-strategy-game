# Sentinel freeze and development replay review (#154)

Balanced remains champion. This freeze identifies one local candidate for play and validation. It makes no strength claim. Both openings in the Terran review and the human games are development evidence. Keep them out of training and independent qualification.

## Build and settings

Use **e3090005f6d838e31d9dbb7f00b474f67f7323a9** for both seats. The league's rules revision **8ea567b90c3398e3b27125c65649708512af0af2** has the identical Godot `src` tree **8ec1ccd3e876f16d98a548d34f1cdd66366ea844**. The intervening game-project change concerns Python league scoring only. Published main at `108fa39` lacks 146 commits including the selectable profiles, depth, observation memory, feedback, review tools and league records. This document does not port those changes. Preserve the local Git objects. A checkout with only that main cannot reproduce this comparison.

From a repository with the candidate object, use a fresh directory. The commands below prepare the project without starting a match.

```sh
rev=e3090005f6d838e31d9dbb7f00b474f67f7323a9
git rev-parse "$rev:hex-strategy-game/src"
git diff --exit-code 8ea567b "$rev" -- hex-strategy-game/src
dir=$(mktemp -d)
git archive "$rev" hex-strategy-game docs/ai/tactical-league.json | tar -x -C "$dir"
/Applications/Godot.app/Contents/MacOS/Godot --headless --path "$dir/hex-strategy-game" --import
```

Reproduction host was local macOS arm64 CPU, Godot 4.6.stable.official.89cea1439, Python 3.11. Build with `ArenaPlaytestScenario.build(seed, human_side, profile, "compact_v1", "fast")`. For each AI seat use a fresh GameplayAI per match, `ArenaPlaytestScenario.search_settings(profile, "handwritten")`, consecutive calls to `plan_turn` and resolved feedback. Use Arena suite v4. Handwritten config records budget_ms = 0 because the preview timer does not apply. Preserve the scenario's Command rules and turn cap. Never substitute a profile when absent.

* `balanced` and `vanguard_sentinel` use opponent_response, greedy exploration seed 0, empty evaluator settings and fixed orders, eight actions per unit and four plans per side, at most 16 root simulations including extra proposals. Both disable distinct_threats, joint_edits and selective_depth.
* Sentinel adds forecast_fire, secure_entry, vary_paths, lead_shot, spread_out, fog_guard, measured_guard, fast_intercept, safe_exit, supported_hold, cover_fire, cache_formation, cache_cover_fire, preserve_race, race_shot, vanguard_depth, defensive_threat, coordinated_plans, tactical_trade, stage_support, hidden_memory, hidden_fire, hidden_home and confirmed_losses.
* Sentinel's separate Vanguard refinement polls at 4.5 seconds from decision start including observation and root, reserving 0.5 seconds of the 5-second budget. Balanced has no such refinement. Equal root caps do not establish equal total work. Keep timing and total simulations separate for validation. Keep Combined and Coordinated frozen.

## Worker Screen 9620, human Terran versus Sentinel Zerg

The local inventory had 14 Terran traces, 11 on this opening, two against Sentinel. Exact replay matched all 23 AI order arrays including paths. The first game ended with Zerg elimination victory on turn 11. The second reached turn 12 **unresolved**.

* Turns 1–2 matched. On turn 3 the human Excavator took a wider route in game two. Both searches still covered the unseen Scout's true cell among four possibilities. It returned to sight on turn 4. The Marine sidestepped on turn 4 in game two, avoiding the Hydra's turn 4 and 5 shots. The first different Zerg orders were the Shardling and Zergling moves on turn 5, after that visible change. Both games still had five then nine possible Excavator cells on turns 4 and 5.
* In game one the Excavator reappeared on turn 6. The Hydra hit its approach on turn 7. The Zergling attacked the Scout on turns 7–8 and survived. The Hydra returned to exactly two hexes from Command on turn 9 and hit the incoming Marine twice on turns 10–11.
* In game two the Excavator remained hidden with 12 then 14 possibilities on turns 6–7, reappearing on turn 8. Needle Spine requires **exactly two** hexes. Turn 6 refinement switched from a move ending one hex from Command to three (whole-plan worst score −27.7 to +14). Neither covered Command. On turn 7 a legal ranked move back to range two lost to firing at the Scout. The Hydra stayed three hexes out. The Zergling cleared the Excavator on Command on turn 9 while the Scout killed the Hydra. On turn 12 the Zergling hit the Marine again but died, leaving it on one health. These alternatives identify decisions to inspect. Their eventual outcomes are unknown.

## AI Terran, same seed and same Zerg opponent

The five existing games reproduced 39 Terran decisions, all final hashes and verdicts. No Terran depth deadline fired. Ranks below start at zero.

**Baneling Flank 1701 vs Balanced.** Sentinel and Coordinated lost Command on turn 5. Combined took enemy Command on turn 8. First split at turn 3. All three preferred moving the Scout at root. Combined also admitted the same Marine moves paired with a Scout shot at the Baneling's cell. Depth selected this rank 2 plan (worst 326.3 versus 228). Sentinel and Coordinated lacked that combination among four scored plans. Sentinel used 14 root simulations and skipped the extra alternative because a full reply set could exceed 16. That budget check precedes proposal generation, so the skipped proposal's identity is unknown. On turn 4 both refined Sentinel rows already had losing worst cases. Investigate earlier plan coverage before altering scores.

**Hydra Crossfire 33377 vs Combined.** Coordinated reached the turn 11 limit unresolved. No Combined self-pair exists. On turn 4 both Hydras were unseen. Coordinated moved the Marine homeward and repositioned the Scout. That pair was absent from Sentinel's five ranked plans. Two forward moves took a 200-point hidden penalty and fell outside refinement. The three remaining plans tied at 650 even after depth. Sentinel fired at empty ground and advanced the Scout. Turn 5 was a ranking reversal. Depth preferred firing the Scout over moving it (worst 6 versus 0), and the Scout died that turn. The lone Marine reversed direction, returning too late. On turn 10 only the incumbent qualified for depth (`no_contest`), and Combined took Command. Neither the tie nor the missing plan establishes a forced loss.

## Private reproduction

On the evidence host, run from any linked worktree with the frozen object and original recordings available.

```sh
evidence="$(git rev-parse --git-common-dir)/arena-evidence"
python3.11 "$evidence/sentinel-154/check.py"
```

The local helper verifies the league checksums, imports a fresh archive, runs hidden_review in `sentinel` mode, and separately compares fixed and branch orders to recorded AI orders. The runner's built-in exact control targets Coordinated. Use only legal human orders and stop any changed continuation at its first incompatible submission. Neither replay diverged. The helper instruments replay_tactical_league in the temporary copy to replan Terran before revealing orders, validate both submissions, deliver feedback and compare root work and stop reasons. Inspect private outputs `human` and `league` alongside the helper. No private inputs, per-turn dumps or device paths belong in Git. Missing local evidence blocks reproduction.
