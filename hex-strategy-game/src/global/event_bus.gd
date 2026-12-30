extends Node
## Event bus: signals are emitted from other scripts (units, UI). Suppress unused_signal in this file.
@warning_ignore_start("unused_signal")
signal show_move_acs(acs)
signal show_attack_acs(acs, from_cell)
signal show_move_path(ac, from_cell)
signal show_selected_unit_cell(cell)
signal planning_started
signal planning_complete
signal execute_turn_requested
signal replay_turn_requested(turn_number: int)
signal unit_selected_for_planning(unit)
signal unit_pick_requested(unit)
signal show_units_panel(units: Array)
signal show_replay_summary(lines: Array, title: String)
signal action_key_selected(action_key)
signal turn_changed(turn_number)
signal replay_available_changed(available: bool)
signal replay_history_changed(turn_numbers: Array, selected_turn: int)
signal replay_started
signal replay_finished
## LLM opponent planning (Phase 2). `status` examples: idle, requesting, waiting, parsing, ready, failed, partial.
signal llm_planning_status(status: String, detail: String)
## Player requests re-running the LLM batch after a failure.
signal llm_retry_requested
## LLM thinking: surfaces model chain-of-thought + parsed output fields from the latest batch.
## `source` is "ai" for the primary LLM or "drill:<group>" for a drill LLM batch.
## `thinking` is the raw reasoning tokens (empty when the model/provider doesn't expose them).
signal llm_thinking_updated(source: String, thinking: String, opponent_prediction: String, reasoning_summary: String)
## Phase 4 post-game learnings (scenario picker may show a short status line).
signal post_game_learning_message(text: String)
## Resource events: supports unit-driven and scripted/environmental depletion.
signal tile_resource_deplete_requested(q: int, r: int, amount: int, reason: String)
signal tile_resource_changed(q: int, r: int, resource_type: String, amount: int, max_amount: int, reason: String)
signal tile_resource_depleted(q: int, r: int, resource_type: String, reason: String)
@warning_ignore_restore("unused_signal")

signal playback_changed(active: bool)
signal skip_playback_requested
signal cycle_playback_speed_requested
signal toggle_replay_pause_requested
signal replay_step_requested(direction: int)
signal replay_restart_requested
signal replay_navigation_changed(can_previous: bool, can_next: bool)
signal playback_controls_changed(rate: float, replay: bool, paused: bool)
