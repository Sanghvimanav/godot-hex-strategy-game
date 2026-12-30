"""Local AI checks and offline experiment tools."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parent


def godot():
    binary = os.environ.get("GODOT") or shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot"
    path = shutil.which(binary)
    if not path:
        raise ValueError("Set GODOT to the executable for Godot 4.6")
    path = str(Path(path).absolute())
    version = subprocess.check_output([path, "--version"], text=True, timeout=15).strip()
    print(f"Godot {version} ({path})", file=sys.stderr)
    if not version.startswith("4.6."):
        raise ValueError("GODOT must be version 4.6.x")
    return path


def doctor():
    print(f"Python {sys.version.split()[0]} ({sys.executable})", flush=True)
    engine = godot()
    subprocess.run(["git", "--version"], check=True)
    try:
        import torch
    except ImportError:
        raise ValueError("Install PyTorch with python -m pip install -r ml/requirements.txt")
    if not (2, 2) <= tuple(map(int, torch.__version__.split(".")[:2])) < (3, 0):
        raise ValueError("Install PyTorch >=2.2,<3 from ml/requirements.txt")
    print(f"PyTorch {torch.__version__}", flush=True)
    return engine


def audit(queue):
    from research_controller import Controller
    from research_pilot import audit as audit_pilot

    if queue is None:
        common = subprocess.check_output(["git", "rev-parse", "--git-common-dir"], cwd=ROOT, text=True)
        queue = ROOT / common.strip() / "arena-evidence/v1.4a/pilot140/queue"
    if queue.is_symlink() or not (queue / "queue.json").is_file():
        raise ValueError("Expected a stopped #140 queue directory")
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "queue"
        if target.resolve().is_relative_to(queue.resolve()):
            raise ValueError("Set TMPDIR outside the queue")
        shutil.copytree(queue, target, symlinks=True)
        if any(path.is_symlink() for path in target.rglob("*")):
            raise ValueError("Refusing symbolic links in the private audit copy")
        controller = Controller(target)
        controller.read_snapshot()
        result = audit_pilot(controller)
    if result != json.loads((ROOT / "docs/ai/pilot140/audit.json").read_text()):
        raise ValueError("Audit differs from the published #140 index")
    print(json.dumps(result, indent=2, sort_keys=True))


def test(integration):
    engine = doctor()
    command = [engine, "--headless", "--path", "."]
    subprocess.run(command + ["--import"], cwd=PROJECT, check=True)
    subprocess.run(command + ["res://tests/test_runner.tscn"], cwd=PROJECT, check=True)
    env = os.environ.copy()
    if integration:
        env["GODOT"] = engine
    else:
        env.pop("GODOT", None)
    subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "ml/tests", "-v"],
                   cwd=ROOT, env=env, check=True)


def main(args):
    if sys.version_info[:2] != (3, 11):
        raise ValueError("Set PYTHON to a Python 3.11 interpreter")
    if args[:1] == ["train-local"]:
        sys.path.insert(0, str(ROOT))
        from ml.mac_training import main as train_local
        train_local(args[1:])
    elif args[:1] == ["supervised"]:
        import supervised
        sys.exit(supervised.main(args[1:]))
    elif args == ["doctor"]:
        doctor()
    elif args in (["test"], ["test", "--integration"]):
        test("--integration" in args)
    elif args[:1] == ["replay"]:
        from replay_verify import run
        sys.exit(run(args[1:], godot, PROJECT))
    elif args[:1] == ["experiment"] and args[1:2] != ["audit"] and not (
            args[1:2] == ["validate"] and len(args) > 2 and not args[2].startswith("-")):
        import experiment_cli
        sys.exit(experiment_cli.main(args[1:]))
    elif args[:2] == ["experiment", "validate"]:
        os.environ["GODOT"] = godot()
        os.execv(sys.executable, [sys.executable, str(PROJECT / "tools/research_preflight.py"), *args[2:]])
    elif args[:2] == ["experiment", "audit"] and len(args) <= 3:
        audit(Path(args[2]) if len(args) == 3 else None)
    else:
        raise ValueError("Usage: scripts/ai doctor | test [--integration] | train-local --help | supervised --help | replay --help | experiment audit [QUEUE] | experiment validate PLAN")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
