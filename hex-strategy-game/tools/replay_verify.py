"""Replay private Arena traces locally. Only summaries cross the worker boundary."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


FIELDS = ("state", "orders", "observation", "budget")


def complete(match, index, mode):
    if not isinstance(match, dict) or match.get("match") != index or not isinstance(match.get("first"), dict):
        return False
    if any(match.get(key) not in ("pass", "fail", "unverifiable") for key in FIELDS):
        return False
    if mode == "compare":
        branch = match.get("comparison")
        return isinstance(branch, dict) and branch.get("status") in (
            "terminal", "incompatible", "recording_end", "error")
    return True


def run(args, godot, project):
    parser = argparse.ArgumentParser(prog="scripts/ai replay")
    parser.add_argument("mode", choices=["verify", "compare"])
    parser.add_argument("trace", nargs="?", type=Path)
    parser.add_argument("--all", action="store_true", help="discover trace.json under --root or ARENA_PLAYTESTS")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--challenger", help="explicit handwritten Arena profile for comparison")
    options = parser.parse_args(args)
    if options.challenger == "-" or (options.mode == "compare") != bool(options.challenger):
        parser.error("use --challenger PROFILE only and always with compare")
    if options.all:
        root = options.root or os.environ.get("ARENA_PLAYTESTS")
        if not root or options.trace or not Path(root).is_dir():
            parser.error("--all requires an existing --root or ARENA_PLAYTESTS and no file")
        paths = sorted(Path(root).resolve().rglob("trace.json"))
    elif options.trace and not options.root:
        paths = [options.trace.absolute()]
    else:
        parser.error("choose a recording or --all")
    if not paths:
        print(json.dumps({"expected": 0, "matches": [], "error": "empty discovery"}))
        return 1
    if any(path.is_symlink() or not path.is_file() for path in paths):
        raise ValueError("Expected regular trace files")
    with tempfile.TemporaryDirectory() as home:
        manifest = Path(home) / "inputs.json"
        manifest.write_text(json.dumps([str(path) for path in paths]))
        result = subprocess.run(
            [godot(), "--headless", "--quit-after", "5", "--path", str(project), "--log-file", str(Path(home) / "godot.log"),
             "res://tools/replay_verify.tscn", "--", str(manifest), options.challenger or "-"],
            env=dict(os.environ, HOME=home, XDG_DATA_HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home),
            capture_output=True, text=True, timeout=300)
        output = result.stdout + result.stderr
        if result.returncode or "SCRIPT ERROR" in output or "Parse Error" in output:
            raise ValueError("Replay worker failed or reported a script error")
        matches = [json.loads(line.removeprefix("REPLAY ")) for line in result.stdout.splitlines()
                   if line.startswith("REPLAY ")]
        if len(matches) != len(paths) or not all(
                complete(match, index, options.mode) for index, match in enumerate(matches, 1)):
            raise ValueError("Incomplete replay")
        print(json.dumps({"expected": len(paths), "matches": matches}))
        if options.mode == "compare":
            return int(any(m["state"] != "pass" or m["observation"] == "fail"
                           or m["comparison"]["status"] == "error" for m in matches))
        return int(any(m["first"] or any(m[k] != "pass" for k in FIELDS) for m in matches))
