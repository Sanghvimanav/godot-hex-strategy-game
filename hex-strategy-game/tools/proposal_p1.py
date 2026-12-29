"""Consolidated P1 engineering checks. No measured entry point."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from proposal_budget import Deadline
from sentinel_screen import roster

from handwritten_arena import PROJECT
from proposal_dry_run import r01_plan, rehearse_r01, validate
from proposal_r02 import r02_plan, rehearse_r02
from proposal_r03 import r03_plan, rehearse_r03
from proposal_r04 import r04_plan, rehearse_r04


def plans():
    return dict(R01=r01_plan(), R02=r02_plan(), R03=r03_plan(), R04=r04_plan())


def puzzle_report(godot, checkpoint):
    """Run both seats of the public puzzle battery with fixed Sentinel settings."""
    budget = Deadline(45)
    settings = roster()["terran"]["vanguard_sentinel"]["settings"]
    if checkpoint:
        settings["proposal_checkpoint"] = checkpoint
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        source, target = folder / "settings.json", folder / "puzzles.json"
        source.write_text(json.dumps(settings))
        subprocess.run([godot, "--headless", "--log-file", folder / "puzzles.log",
                        "--path", PROJECT, "res://tools/tactical_puzzles.tscn", "--", source, target],
                       check=True, timeout=budget.remaining())
        suite = json.loads(target.read_bytes())
    if suite["pool"] != "diagnostic" or len(suite["by_skill"]) != 10:
        raise ValueError("expected ten diagnostic puzzles")
    for results in suite["by_skill"].values():
        if set(results) != {"terran", "zerg"}:
            raise ValueError("incomplete diagnostic seats")
        for result in results.values():
            if result["proposal"].get("sha256") != (checkpoint and checkpoint["sha256"]):
                raise ValueError("unexpected puzzle checkpoint")
    budget.remaining()
    return suite["by_skill"]


def _finish(godot, folder, name, slot):
    budget = Deadline(45)
    source = Path(slot["replay"]["path"])
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != slot["replay"]["sha256"]:
        raise ValueError("changed capped replay")
    if any(game["status"] != "turn_limit" for game in json.loads(raw)["games"]):
        raise ValueError("expected one-turn caps")
    target = folder / f"finish-{name}.json"
    subprocess.run([godot, "--headless", "--log-file", folder / f"finish-{name}.log",
                    "--path", PROJECT, "res://tests/proposal_finish.tscn", "--", source, target],
                   check=True, timeout=budget.remaining())
    raw = target.read_bytes()
    pair = json.loads(raw)
    checkpoint = pair["roster"]["learned"]["settings"]["proposal_checkpoint"]
    if checkpoint["sha256"] != slot["checkpoint_sha256"] or any(
            game["history"][0]["learned"]["sha256"] != checkpoint["sha256"] for game in pair["games"]):
        raise ValueError("unmatched terminal checkpoint")
    budget.remaining()
    return dict(path=str(target), sha256=hashlib.sha256(raw).hexdigest()), checkpoint


def rehearse_p1(records, godot, folder, corpus):
    validate_plans(records)
    reports = {}
    folder = Path(folder)
    for key, run in dict(R01=rehearse_r01, R02=rehearse_r02, R03=rehearse_r03, R04=rehearse_r04).items():
        dest = folder / key
        dest.mkdir()
        reports[key] = run(records[key], godot, dest, corpus)
        if reports[key]["corpus_sha256"] != corpus.sha256:
            raise ValueError("unmatched corpus")

    terminal, caps = {}, {}
    puzzles = {"disabled": puzzle_report(godot, None)}
    for name, slot in reports["R04"]["models"].items():
        identities = {slot["checkpoint_sha256"]}
        identities.update(seat["sha256"] for seat in reports["R03"]["arms"][name]["parity"].values())
        for key in ("R01", "R02"):
            if name in reports[key]:
                identities.add(reports[key][name]["sha256"])
        if len(identities) != 1:
            raise ValueError(f"unmatched {name} checkpoint")
        terminal[name], checkpoint = _finish(godot, folder, name, slot)
        puzzles[name] = puzzle_report(godot, checkpoint)
        for skill, sides in puzzles["disabled"].items():
            for side, reference in sides.items():
                row = puzzles[name][skill][side]
                if any(row[k] != reference[k] for k in ("alternatives", "reply", "visible_enemies", "turn")):
                    raise ValueError(f"unmatched diagnostic controls for {name} {skill} {side}")
        caps[name] = len(slot["seats"])
    validate_plans(records)
    return dict(records=records, reports=reports, terminal=terminal, caps=caps, puzzles=puzzles, recommendation=None)


def validate_plans(records):
    expected = plans()
    if records.keys() != expected.keys():
        raise ValueError("expected four P1 records")
    for key, plan in expected.items():
        validate(records[key], plan)
