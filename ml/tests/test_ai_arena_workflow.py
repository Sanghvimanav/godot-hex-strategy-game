import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ai-arena.yml"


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
        self.assertIn("artifacts/lifecycle/receipt.json", workflow)


if __name__ == "__main__":
    unittest.main()
