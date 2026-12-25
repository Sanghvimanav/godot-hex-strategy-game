"""Rebuild the PR Arena training examples from Value Model Experiment 73."""

import os
import runpy
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


REVISION = "0e6e0242079d8210d73a9cd85c4611f51be2c914"
ROOT = Path(__file__).resolve().parents[2]
SHARDS = 4


def validate(manifest: dict) -> None:
    required = {
        "rules_version": REVISION, "preset": "diverse", "generation_shards": SHARDS,
        "games_requested": 58, "games_failed": 0, "trace_count": 58,
    }
    for key, expected in required.items():
        if manifest[key] != expected:
            raise ValueError(f"Expected {key}={expected}, got {manifest[key]}")
    families = {game["scenario_id"] for game in manifest["games"] if game["labeled"]}
    if manifest["games_labeled"] / 58 < 0.4 or len(families) < 4 or manifest["example_count"] <= 0:
        raise ValueError("Experiment 73 diverse training coverage is insufficient")


def generate(work: Path, output: Path) -> None:
    archive = work / "training.tar"
    subprocess.run([
        "git", "archive", "-o", archive, REVISION, "hex-strategy-game",
        "ml/value_model/merge_generation_shards.py",
    ], cwd=ROOT, check=True)
    subprocess.run(["tar", "-xf", archive], cwd=work, check=True)
    project = work / "hex-strategy-game"
    tools = project / "tools"
    # Keep the original generator and rules intact. Holding unit resources avoids
    # repeated disk loads as the simulation creates and discards temporary states.
    (tools / "warm_dataset.gd").write_text('''extends "res://tools/self_play_dataset.gd"

var definitions := []

func _ready() -> void:
    for file in DirAccess.get_files_at("res://src/unit/definitions"):
        if file.ends_with(".tres"):
            definitions.append(load("res://src/unit/definitions/" + file))
    super._ready()
''')
    scene = (tools / "self_play_dataset.tscn").read_text()
    (tools / "warm_dataset.tscn").write_text(scene.replace("self_play_dataset.gd", "warm_dataset.gd"))
    godot = [os.environ.get("GODOT", "godot"), "--headless", "--path", project]
    subprocess.run([*godot, "--log-file", work / "import.log", "--import"], check=True)

    def shard(index):
        subprocess.run([
            *godot, "--log-file", work / f"{index}.log", "res://tools/warm_dataset.tscn", "--",
            "--preset=diverse", f"--rules-version={REVISION}", f"--shard-count={SHARDS}",
            f"--shard-index={index}", f"--out={work}/shards/{index}",
        ], check=True)

    with ThreadPoolExecutor(max_workers=SHARDS) as pool:
        list(pool.map(shard, range(SHARDS)))
    merger = runpy.run_path(str(work / "ml/value_model/merge_generation_shards.py"))
    manifest = merger["merge_self_play"](work / "shards", work / "merged")
    validate(manifest)
    print({key: manifest[key] for key in (
        "games_requested", "games_labeled", "games_failed", "example_count", "trace_count"
    )})
    output.mkdir(parents=True, exist_ok=True)
    (output / "checkpoint_source.txt").write_text(f"regenerated-pr-training:git:{REVISION}:diverse:4-shards\n")
    (output / "examples.jsonl").write_bytes((work / "merged/examples.jsonl").read_bytes())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        generate(Path(directory), Path(sys.argv[1]))
