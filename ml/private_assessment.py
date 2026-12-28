"""Persist a diagnostic assessment on the runner's private per-attempt mount."""

import argparse
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path


def destination(root: Path, private: Path, checkout: Path) -> Path:
    info = root.stat()
    if (root.resolve() != root or not root.is_mount() or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("expected a private runner-owned assessment mount")
    for path in (private.resolve(), checkout.resolve()):
        if root.is_relative_to(path) or path.is_relative_to(root):
            raise ValueError("assessment storage must be separate")
    target = root / "assessment.json"
    if target.exists() or target.is_symlink():
        raise FileExistsError("use a fresh assessment volume for each attempt")
    return target


def assessment(work: Path, kind: str, epochs: int) -> dict:
    # Use the receipt validated by merge. Neither trainer resumes weights.
    ranked = kind == "ranked"
    dataset = work / ("merged" if ranked else "self_play")
    receipt = json.loads((dataset / "manifest.json").read_bytes())["training_export"]
    metrics = json.loads((work / "metrics.json").read_bytes())
    names = ["validation_examples", "eval_mse", "validation_conflicting_input_groups"]
    if ranked:
        names.extend(["validation_ranking_pairs", "eval_ranking_accuracy", "eval_ranking_loss"])
    else:
        names.extend(["eval_nonterminal_examples", "neural_eval_sign_accuracy_nonterminal",
                      "handwritten_eval_sign_accuracy_nonterminal"])
    if any(type(metrics[key]) not in (int, float) for key in names):
        raise ValueError("expected numeric checkpoint measurements")
    checkpoint = work / ("ranked.pt" if ranked else "value_model.pt")
    if not checkpoint.stat().st_size:
        raise ValueError("empty checkpoint")
    with checkpoint.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "schema_version": 1,
        "kind": kind,
        "epochs": epochs,
        "checkpoint_sha256": digest,
        "training_parent_sha256": None,
        "generator_ancestry": [node["sha256"] for node in receipt["ancestry"]],
        "experiment_id": receipt["experiment_id"],
        "plan_sha256": receipt["plan_sha256"],
        "code_revision": receipt["code_revision"],
        "metrics": {key: metrics[key] for key in names},
        "promotion_eligible": False,
        "retention_status": "not_retained",
        "rationale": "Held-out diagnostics alone cannot establish playing strength or justify reuse as a parent.",
        "suggested_use": "Compare held-out ranking errors." if ranked else "Compare value accuracy against handwritten.",
    }


def persist(target: Path, record: dict | None) -> None:
    # Preflight exercises the same filesystem without publishing a record.
    with tempfile.NamedTemporaryFile(dir=target.parent) as temp:
        temp.write(json.dumps(record, allow_nan=False).encode() + b"\n")
        temp.flush()
        os.fsync(temp.fileno())
        # Hard linking publishes atomically without replacing an earlier assessment.
        link = target if record is not None else Path(temp.name + ".probe")
        os.link(temp.name, link)
        if record is None:
            link.unlink()
    directory = os.open(target.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["value", "ranked"])
    parser.add_argument("epochs", type=int)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    private = Path(os.environ["PRIVATE"])
    output = destination(Path("/mnt/private-assessments"), private, Path.cwd())
    persist(output, None if args.preflight else assessment(private / "work", args.kind, args.epochs))
