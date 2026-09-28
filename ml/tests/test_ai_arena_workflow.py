import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ai-arena.yml"
COLLECTOR_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "collect-ai-arena-completion.yml"


class AiArenaWorkflowTests(unittest.TestCase):
    def test_manual_arena_accepts_an_optional_experiment_id_and_publishes_a_receipt(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")

        self.assertRegex(
            workflow,
            r"experiment_id:\n"
            r"\s+description: Planned Experiment record ID \(leave empty for an untracked run\)\n"
            r"\s+required: false\n"
            r"\s+default: \"\"\n"
            r"\s+type: string",
        )
        self.assertIn("EXPERIMENT_ID: ${{ inputs.experiment_id }}", workflow)
        self.assertIn("Write lifecycle receipt", workflow)
        self.assertIn('"tracking_state": "planned" if experiment_id else "untracked"', workflow)
        self.assertIn('"source_run_id": int(os.environ["GITHUB_RUN_ID"])', workflow)
        self.assertIn('"source_run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"])', workflow)
        self.assertIn('"commit_sha": os.environ["GITHUB_SHA"]', workflow)
        self.assertIn('"merged_artifact_name": os.environ["MERGED_ARTIFACT_NAME"]', workflow)
        self.assertIn('"arena_inputs": {', workflow)
        self.assertIn('"champion_evaluator": os.environ["CHAMPION_EVALUATOR"]', workflow)
        self.assertIn('"challenger_evaluator": os.environ["CHALLENGER_EVALUATOR"]', workflow)
        self.assertIn("artifacts/lifecycle/receipt.json", workflow)

    def test_trusted_manual_arena_completions_use_a_serialized_direct_collector(self) -> None:
        workflow = COLLECTOR_WORKFLOW.read_text(encoding="utf-8")

        self.assertIn("workflow_run:", workflow)
        self.assertIn('workflows: ["AI Arena"]', workflow)
        self.assertIn("types: [completed]", workflow)
        self.assertIn("github.event.workflow_run.event == 'workflow_dispatch'", workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", workflow)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("actions: read", workflow)
        self.assertIn("group: experiment-lifecycle-writers", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("collect_ai_arena_completion.py", workflow)
        self.assertIn("git commit", workflow)

    def test_recovery_scan_runs_every_six_hours_without_dispatching_arena_work(self) -> None:
        workflow = COLLECTOR_WORKFLOW.read_text(encoding="utf-8")

        self.assertIn("schedule:", workflow)
        self.assertRegex(workflow, r"cron: ['\"]\d+ \*/6 \* \* \*['\"]")
        self.assertIn("github.event_name == 'schedule'", workflow)
        self.assertIn("recover_ai_arena_completions.py", workflow)
        self.assertIn("actions/workflows/ai-arena.yml/runs?event=workflow_dispatch", workflow)
        self.assertIn('"--paginate", "--slurp"', workflow)
        self.assertIn("timedelta(days=14)", workflow)
        self.assertNotIn("gh workflow run", workflow)
        self.assertNotIn("workflow_dispatch:", workflow)


if __name__ == "__main__":
    unittest.main()
