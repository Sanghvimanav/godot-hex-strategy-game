"""Stage trusted AI Arena evidence for a read-only recovery review."""

import json
import os
import re
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


REPOSITORY = os.environ["GITHUB_REPOSITORY"]
API = f"/repos/{REPOSITORY}/actions"
OUTPUT = Path("artifacts")


def pages(path, field):
    response = subprocess.check_output(["gh", "api", "--paginate", "--slurp", f"{API}/{path}"])
    return [item for page in json.loads(response) for item in page[field]]


def stage_merged(run):
    run_id = int(run["id"])
    artifacts = pages(f"runs/{run_id}/artifacts?per_page=100", "artifacts")
    pattern = rf"ai-arena-(smoke|fast|full)-(2x2|4x4|6x6|8x8)-{int(run['run_number'])}"
    matches = [a for a in artifacts if not a["expired"] and re.fullmatch(pattern, a["name"])]
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError(f"Ambiguous merged evidence for run {run_id}")
    artifact = matches[0]
    artifact_id = int(artifact["id"])
    with tempfile.TemporaryFile() as output:
        subprocess.run(["gh", "api", f"{API}/artifacts/{artifact_id}/zip"], check=True, stdout=output)
        with zipfile.ZipFile(output) as archive:
            # Read only known members, never use archive paths as output paths.
            members = ["lifecycle/receipt.json", "arena_merged/manifest.json"]
            names = archive.namelist()
            if names.count("manifest.json") == 1 and not any(name in names for name in members):
                # Older Arena uploads put the manifest at the root and had no receipt.
                return None
            for name in members:
                if names.count(name) != 1 or archive.getinfo(name).file_size > 32 * 1024**2:
                    raise ValueError(f"Missing, duplicate or oversized {name} for run {run_id}")
            receipt, manifest = map(archive.read, members)
    identity = {
        "source_run_id": run_id, "source_run_attempt": run["run_attempt"],
        "commit_sha": run["head_sha"], "merged_artifact_name": artifact["name"],
    }
    actual = json.loads(receipt)
    if any(actual.get(key) != value for key, value in identity.items()):
        raise ValueError(f"Receipt does not match run {run_id}")
    target = OUTPUT / "recovery" / str(run_id)
    target.mkdir(parents=True, exist_ok=True)
    (target / "receipt.json").write_bytes(receipt)
    (target / "manifest.json").write_bytes(manifest)
    return {
        "id": artifact_id,
        "name": artifact["name"],
        "url": f"{os.environ['GITHUB_SERVER_URL']}/{REPOSITORY}/actions/runs/{run_id}/artifacts/{artifact_id}",
    }


def trusted(run):
    return (
        run["name"] == "AI Arena"
        and run["path"] == ".github/workflows/ai-arena.yml"
        and run["event"] == "workflow_dispatch"
        and (run.get("head_repository") or {}).get("full_name") == REPOSITORY
        and run["head_branch"] == os.environ["DEFAULT_BRANCH"]
        and run["conclusion"] is not None
    )


def main():
    OUTPUT.mkdir(exist_ok=True)
    runs = pages("workflows/ai-arena.yml/runs?event=workflow_dispatch&per_page=100", "workflow_runs")
    cutoff = datetime.now(timezone.utc) - timedelta(days=14)
    recent = {
        run["id"]: run for run in runs
        if datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00")) >= cutoff
    }
    # A persisted binding can outlive the artifact retention window.
    for path in Path("docs/experiments/records").glob("*.json"):
        record = json.loads(path.read_text())
        binding = record.get("run_binding") or {}
        if record["status"] == "in_progress" and binding.get("workflow_name") == "AI Arena":
            run_id = int(binding["source_run_id"])
            if run_id not in recent:
                recent[run_id] = json.loads(subprocess.check_output(["gh", "api", f"{API}/runs/{run_id}"]))

    sources = []
    for run in recent.values():
        if not trusted(run):
            continue
        source = {
            "workflow_name": run["name"], "event_name": run["event"], "conclusion": run["conclusion"],
            "source_run_id": run["id"], "source_run_attempt": run["run_attempt"], "commit_sha": run["head_sha"],
            "recorded_at": run["updated_at"], "arena_started_at": run["created_at"],
            "pipeline_ended_at": run["updated_at"],
        }
        if run["conclusion"] in {"success", "failure"}:
            artifact = stage_merged(run)
            if artifact:
                source["merged_artifact"] = artifact
        sources.append(source)
    (OUTPUT / "source-runs.json").write_text(json.dumps({"workflow_runs": sources}, indent=2))


if __name__ == "__main__":
    main()
