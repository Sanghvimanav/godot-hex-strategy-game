"""Run local factory checks in a reviewed, disposable linked worktree."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


LOCK = Path("/tmp/hex-factory-runner.lock")
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
SYSTEM_ENV = {"PATH": SYSTEM_PATH, "TMPDIR": tempfile.gettempdir()}


def git_path(root, option):
    result = subprocess.check_output(
        ["/usr/bin/git", "rev-parse", "--path-format=absolute", option],
        cwd=root, env=SYSTEM_ENV, text=True,
    )
    return Path(result.rstrip("\n")).resolve(strict=True)


def linked_common(work):
    common = git_path(Path(__file__).resolve().parents[1], "--git-common-dir")
    if (git_path(work, "--show-toplevel") != work
            or git_path(work, "--git-common-dir") != common
            or git_path(work, "--git-dir").parent != common / "worktrees"):
        raise ValueError("Select a linked worktree of the factory repository")
    return common


def check_preparation(work):
    """Check the committed worktree before launching expensive preparation tests."""
    if "HEX_PREPARATION" not in os.environ:
        return
    spec = json.loads(os.environ["HEX_PREPARATION"])
    supply = subprocess.check_output(["/usr/bin/pmset", "-g", "batt"], text=True,
                                     env=SYSTEM_ENV, timeout=2)
    if not supply.startswith("Now drawing from 'AC Power'\n"):
        raise ValueError("Wait for AC power")
    if subprocess.check_output(["/usr/bin/git", "status", "--porcelain", "--untracked-files=all"],
                               cwd=work, env=SYSTEM_ENV):
        raise ValueError("Expected a clean preparation worktree")
    diff = subprocess.check_output(
        ["/usr/bin/git", "diff", "--raw", "--no-renames", "--ignore-submodules=none",
         spec["base"], "HEAD", "--"], cwd=work, text=True, env=SYSTEM_ENV)
    if not diff:
        raise ValueError("No committed preparation changes")
    for row in diff.splitlines():
        meta, path = row.split("\t")
        old, new, _, _, change = meta.split()
        if (path not in spec["paths"] or (old, new, change) not in
                {(":000000", "100644", "A"), (":100644", "100644", "M")}):
            raise ValueError("Unapproved preparation diff")


def check(work, command):
    common = linked_common(work)
    check_preparation(work)
    launcher = work / "scripts/ai"
    if launcher.resolve(strict=True) != launcher or not launcher.is_file():
        raise ValueError("Expected a regular scripts/ai in the selected worktree")
    python = common / "hex-factory-env/bin/python"
    if not os.access(python, os.X_OK):
        raise ValueError(f"Provision Python 3.11 with PyTorch at {python}")
    engine = Path(os.environ.get("GODOT") or "/Applications/Godot.app/Contents/MacOS/Godot")
    with tempfile.TemporaryDirectory(dir="/tmp") as tools:
        # Mock engines embed sys.executable in a shebang. Keep the venv
        # intact while avoiding spaces in paths such as Application Support.
        if any(c.isspace() for c in str(python)):
            alias = Path(tools) / "venv"
            alias.symlink_to(python.parents[1], target_is_directory=True)
            python = alias / "bin/python"
        (Path(tools) / "godot").symlink_to(engine.resolve(strict=True))
        env = {
            **SYSTEM_ENV,
            "HOME": str(Path.home()),
            "PATH": f"{tools}:{SYSTEM_PATH}:{python.parent}",
            "PYTHON": str(python),
            "PYTHONNOUSERSITE": "1",
            "GODOT": str(engine.absolute()),
        }
        return subprocess.run([launcher, *command], cwd=work, env=env).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("command", choices=["doctor", "test"])
    parser.add_argument("--integration", action="store_true")
    args = parser.parse_args()
    command = [args.command]
    if args.integration:
        if args.command != "test":
            parser.error("--integration requires test")
        command.append("--integration")
    # Independent of the shared factory admission lock held by the caller.
    try:
        LOCK.mkdir(mode=0o700)
    except FileExistsError:
        print(f"Factory runner busy ({LOCK}). Inspect stale locks manually.", file=sys.stderr)
        return os.EX_TEMPFAIL
    try:
        return check(args.worktree.resolve(strict=True), command)
    finally:
        LOCK.rmdir()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Factory runner failed: {error}")
