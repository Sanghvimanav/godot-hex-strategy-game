"""Run the public proposal and demonstration fixtures required on every PR."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


MODULES = (
    "ml.tests.test_proposal_e05",
    "ml.tests.test_proposal_comparison",
    "ml.tests.test_phase1_demos",
    "ml.tests.test_c0_value",
    "ml.tests.test_c0_reply",
)
REQUIRED = {
    "ml.tests.test_c0_value.C0ValueTest.test_native_projection_matches_python_with_colocated_units_and_fog",
    "ml.tests.test_c0_reply.ReplyTest.test_engine_ranks_observed_actions_and_checks_samples",
    "ml.tests.test_proposal_e05.ProposalE05Test.test_rehearsal_pairs_verify_and_report_winning_displacement",
    "ml.tests.test_phase1_demos.PracticeImport.test_repeat_and_extend_a_private_snapshot",
} | {
    f"ml.tests.test_proposal_comparison.ComparisonTest.{name}"
    for name in (
        "test_new_comparisons_require_practice_ancestry_and_exclude_every_snapshot",
        "test_only_reserved_fresh_geometries_can_reach_comparison_dispatch",
        "test_synthetic_scorer_preserves_linear_movement_orders_and_search_work",
        "test_comparison_rejects_stale_missing_and_incompatible_models_before_play",
        "test_replay_binds_effective_format_and_schema_from_minimal_descriptor",
        "test_same_observation_control_and_live_orders_replay_for_both_factions",
        "test_no_dispatch_without_admission_time_and_fresh_validation_openings",
        "test_receipt_reports_decisions_and_caps_but_rejects_changed_orders",
        "test_identical_team_in_reverse_order_does_not_displace_an_alternative",
        "test_two_models_swap_factions_under_identical_search_limits",
        "test_fixed_control_ablation_swaps_both_policies_and_replays",
        "test_fixed_control_requires_explicit_matching_arm_and_distinct_policies",
        "test_reply_model_replays_at_the_original_root_width",
        "test_neural_value_replays_only_with_its_source_policy",
        "test_value_requires_same_policy_and_valid_local_checkpoint_before_play",
        "test_value_inference_on_actual_successor_replays_and_matches_python",
        "test_live_value_failure_has_legal_rest_but_no_measured_decision",
    )
}


def run_required(suite, required):
    passed = set()

    class Result(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            passed.add(test.id())

    result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
    missing = required - passed
    if missing:
        raise SystemExit("Required tests did not pass: " + ", ".join(sorted(missing)))
    if not result.wasSuccessful() or result.skipped or result.expectedFailures:
        raise SystemExit("Godot learning tests must all pass without skips")


def main():
    requested = os.getenv("GODOT") or "godot"
    binary = shutil.which(requested)
    if not binary:
        raise SystemExit(f"Godot executable not found: {requested}")
    executable = Path(binary).absolute()
    os.environ["GODOT"] = str(executable)
    os.environ["PATH"] = str(executable.parent) + os.pathsep + os.environ["PATH"]
    result = subprocess.run([os.environ["GODOT"], "--headless", "--import"], cwd="hex-strategy-game")
    if result.returncode:
        raise SystemExit(f"Godot import failed (exit {result.returncode})")
    suite = unittest.defaultTestLoader.loadTestsFromNames(MODULES)
    run_required(suite, REQUIRED)


if __name__ == "__main__":
    main()
