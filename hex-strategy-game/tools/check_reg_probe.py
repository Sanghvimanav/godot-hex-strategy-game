"""Compare completed local regression probe output with two archived T11 arms."""
import json
import sys
from pathlib import Path


def check(output: Path, archive: Path) -> None:
    cases = {}
    views = []
    for line in output.read_text().splitlines():
        if line.startswith("CASE "):
            case = json.loads(line[5:])
            cases[case["seed"], case["first"], case["later"]] = case
        if line.startswith("ROW "):
            view = json.loads(line[4:]).get("view")
            if view:
                views.append(view)
    assert len(views) == 6 and views[::2] == views[1::2]
    for arm, selective in [("control", False), ("s", True)]:
        traces = (archive / f"exp-t11-{arm}" / "traces.jsonl").read_text().splitlines()
        for seed, turn, seat in [(620001, 1, "zerg"), (620002, 2, "terran"), (620004, 3, "terran")]:
            game = next(g for g in map(json.loads, traces)
                        if g["game_id"].endswith(f"-s{seed}-challenger-{seat}"))
            original = cases[seed, selective, selective]["history"]
            changed = cases[seed, not selective, selective]["history"]
            assert len(game["history"]) == len(original)
            for expected, got in zip(game["history"], original):
                for side in ("terran", "zerg"):
                    assert got[side] == expected[side + "_actions"]
                assert got["occ"] == expected["command_hex_occupants_after"]
            assert original[:turn-1] == changed[:turn-1]
            enemy = "terran" if seat == "zerg" else "zerg"
            assert original[turn-1][enemy] == changed[turn-1][enemy]
            assert original[turn-1][seat] != changed[turn-1][seat]
            print(arm, game["game_id"], len(original), "turns matched")


if __name__ == "__main__":
    check(Path(sys.argv[1]), Path(sys.argv[2]))
