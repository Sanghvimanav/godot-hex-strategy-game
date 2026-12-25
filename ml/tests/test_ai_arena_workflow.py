import json
import os
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ai-arena.yml"
COLLECTOR_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "collect-ai-arena-completion.yml"


class AiArenaWorkflowTests(unittest.TestCase):
    def test_pr_regenerates_training_data_before_current_encoder_and_fast_arena(self) -> None:
        workflow = WORKFLOW.read_text()
        self.assertNotIn("9979426623", workflow)
        self.assertIn("fetch-depth: 0", workflow.split("Set up Python")[0])
        self.assertIn("python -m ml.value_model.regenerate_arena_training", workflow)
        self.assertIn("--data artifacts/source/self_play/examples.jsonl", workflow)
        self.assertIn("--split-key source.base_scenario_id", workflow)
        self.assertIn("CHAMPION_EVALUATOR: handwritten", workflow)
        self.assertIn("CHALLENGER_EVALUATOR: neural", workflow)
        self.assertIn("CHALLENGER_PROFILE: fast", workflow)
        self.assertIn("CHAMPION_PROFILE: fast", workflow)

    def test_regeneration_rejects_incomplete_or_unpinned_training_inputs(self) -> None:
        from ml.value_model.regenerate_arena_training import validate

        manifest = {
            "rules_version": "0e6e0242079d8210d73a9cd85c4611f51be2c914",
            "preset": "diverse", "generation_shards": 4,
            "games_requested": 58, "games_failed": 0, "games_labeled": 55,
            "example_count": 652, "trace_count": 58,
            "games": [{"scenario_id": str(i % 8), "labeled": i < 55} for i in range(58)],
        }
        validate(manifest)
        for change in (dict(rules_version="HEAD"), dict(games_requested=57), dict(games_failed=1),
                       dict(trace_count=57), dict(generation_shards=3), dict(example_count=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(manifest | change)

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

    def test_recovery_is_manual_read_only_and_uploads_a_review_bundle(self) -> None:
        workflow = COLLECTOR_WORKFLOW.read_text(encoding="utf-8")

        self.assertIn("on:\n  workflow_dispatch:", workflow)
        self.assertIn("github.ref == format('refs/heads/{0}', github.event.repository.default_branch)", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("actions: read", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertIn("recover_ai_arena_completions.py", workflow)
        self.assertIn("actions/upload-artifact@", workflow)
        self.assertIn("artifacts/source-runs.json", workflow)
        self.assertIn("docs/experiments/records/*.json", workflow)
        for forbidden in ("schedule:", "workflow_run:", ": write", "git push", "git commit", "gh workflow run"):
            self.assertNotIn(forbidden, workflow)


    def download(self, root: Path, responses: dict) -> dict:
        gh = root / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json, sys
from pathlib import Path
if sys.argv[-1].endswith('/zip'):
    assert sys.argv[-1].endswith(('/42/zip', '/43/zip'))
    sys.stdout.buffer.write(Path('legacy.zip' if sys.argv[-1].endswith('/43/zip') else 'merged.zip').read_bytes())
else:
    assert '--paginate' in sys.argv and '--slurp' in sys.argv
    print(json.dumps(json.loads(Path('responses.json').read_text())[sys.argv[-1].split('?')[0]]))
""")
        gh.chmod(0o755)
        (root / "responses.json").write_text(json.dumps(responses))
        subprocess.run(
            [sys.executable, REPO_ROOT / "hex-strategy-game/tools/download_ai_arena_evidence.py"],
            cwd=root, check=True,
            env=dict(os.environ, PATH=f"{root}:{os.environ['PATH']}", DEFAULT_BRANCH="main",
                     GITHUB_REPOSITORY="org/repo", GITHUB_SERVER_URL="https://github.com"),
        )
        return json.loads((root / "artifacts/source-runs.json").read_text())

    def test_empty_scan_still_produces_review_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.download(Path(directory), {
                "/repos/org/repo/actions/workflows/ai-arena.yml/runs": [{"workflow_runs": []}],
            })
            self.assertEqual(result, {"workflow_runs": []})


    def test_recovery_stages_only_trusted_merged_evidence_across_pages(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        run = {
            "name": "AI Arena", "path": ".github/workflows/ai-arena.yml", "id": 7,
            "head_repository": {"full_name": "org/repo"}, "head_branch": "main",
            "event": "workflow_dispatch", "conclusion": "success", "run_number": 12,
            "head_sha": "a" * 40, "run_attempt": 1, "created_at": now, "updated_at": now,
            "actor": {"login": "omit-me"},
        }
        name = "ai-arena-full-4x4-12"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with zipfile.ZipFile(root / "legacy.zip", "w") as archive:
                archive.writestr("manifest.json", "{}")
            with zipfile.ZipFile(root / "merged.zip", "w") as archive:
                archive.writestr("lifecycle/receipt.json", json.dumps({
                    "merged_artifact_name": name, "source_run_id": 7,
                    "source_run_attempt": 1, "commit_sha": run["head_sha"],
                }))
                archive.writestr("arena_merged/manifest.json", "{}")
                archive.writestr("../../leak.txt", "never extract this")
            result = self.download(root, {
                "/repos/org/repo/actions/workflows/ai-arena.yml/runs": [
                    {"workflow_runs": [
                        dict(run, id=1, head_branch="other"),
                        dict(run, id=2, head_repository={"full_name": "fork/repo"}),
                        dict(run, id=3, event="pull_request"),
                        dict(run, id=4, path=".github/workflows/other.yml"),
                    ]},
                    {"workflow_runs": [run, dict(run, id=8, run_number=13)]},
                ],
                "/repos/org/repo/actions/runs/8/artifacts": [
                    {"artifacts": [{"id": 43, "name": "ai-arena-full-4x4-13", "expired": False}]},
                ],
                "/repos/org/repo/actions/runs/7/artifacts": [
                    {"artifacts": [{"id": 1, "name": "ai-arena-manual-shard-1", "expired": False}]},
                    {"artifacts": [{"id": 42, "name": name, "expired": False}]},
                ],
            })
            source, legacy = result["workflow_runs"]
            self.assertNotIn("merged_artifact", legacy)
            self.assertFalse((root / "artifacts/recovery/8").exists())
            self.assertNotIn("actor", source)
            self.assertEqual(source["merged_artifact"]["id"], 42)
            self.assertEqual((root / "artifacts/recovery/7/manifest.json").read_text(), "{}")
            self.assertFalse(list(root.rglob("leak.txt")))


if __name__ == "__main__":
    unittest.main()
