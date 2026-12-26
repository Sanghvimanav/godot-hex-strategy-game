"""Compare matched screening arms and print a compact Markdown scorecard."""
import json
from pathlib import Path
import sys

from arena_comparison import compare


def summary(games):
    outcomes = [[g[role] for g in games] for role in ("control", "trial")]
    counts = ["/".join(str(row.count(k)) for k in "WDLU") for row in outcomes]
    a, b = [2 * row.count("W") + row.count("D") for row in outcomes]
    delta = (b - a) * 50 / len(games)
    change = f"{delta:+.1f}".replace("-", "−")
    return " → ".join(counts) + f" ({change})" + (" ⚠" if delta < -5 else "")


def retreats(turn, side):
    own = {}
    enemies = []
    for group in turn["state_before"]["groups"]:
        for unit in group["units"]:
            if unit["health"] > 0 and unit.get("is_active", True):
                if group["name"] == side:
                    own[unit["unit_id"]] = unit["cell"]
                else:
                    enemies.append(unit["cell"])

    def nearest(cell):
        q, r = cell
        return min(max(abs(q-x), abs(r-y), abs(q+r-x-y)) for x, y in enemies)

    return sum(nearest(a["end_point"]) > nearest(own[a["unit_id"]])
               for a in turn[side + "_actions"] if a["path"])


def matchup(control, trial):
    report = compare([control, trial])
    games = json.loads((control / "manifest.json").read_text())["games"]
    rows = []
    for game in games:
        rows.append(dict(game=game["game_id"], family=game["base_scenario_id"],
                         side=game["challenger_group"], opponent=control.name, overall="Overall"))
    for role, folder in (("control", control), ("trial", trial)):
        results = report["arms"][folder.name]["games"]
        for row, line in zip(rows, (folder / "traces.jsonl").read_text().splitlines()):
            history = json.loads(line)["history"]
            result = results[row["game"]]
            side = row["side"]
            row[role] = {"challenger": "W", "champion": "L", "draw": "D", "unresolved": "U"}[result["outcome"]]
            moves = sum(retreats(t, side) for t in history)
            holds = sum(t["command_hex_capture_completed"][side] for t in history)
            row[role + "_detail"] = f"{row[role]} {moves}/{holds}"
    return rows


def table(rows, field):
    for value in dict.fromkeys(g[field] for g in rows):
        group = [g for g in rows if g[field] == value]
        print("|", value, "|", summary(group), "|",
              " | ".join(summary([g for g in group if g["side"] == side])
                         for side in ("terran", "zerg")), "|")


def report(pairs):
    # Each matchup may vary the opponent and openings, never the policies being tested.
    expected = {}
    for pair in pairs:
        for role, folder in zip(("control", "trial"), pair):
            manifest = json.loads((folder / "manifest.json").read_text())
            identity = {key: manifest[key] for key in (
                "code_revision", "rules_version", "arena_suite_version", "map_profile", "preset",
                "challenger_profile", "challenger_settings")}
            if expected.setdefault(role, identity) != identity:
                raise ValueError(f"incompatible screening revision or {role} policy in {folder.name}")
    rows = []
    for a, b in pairs:
        rows.extend(matchup(a, b))
    print("# Matched screen\n")
    print("W/D/L/turn limit for control → trial (percentage point change). ⚠ marks declines over five points.\n")
    print("| Opponent or family | Both | Terran | Zerg |\n|---|---|---|---|")
    table(rows, "overall")
    table(rows, "opponent")
    table(rows, "family")
    print("\n## Replays\n")
    print("Outcome and retreat orders/completed captures for the tested seat. ! marks new losses.")
    print("Replay IDs follow manifest order in both traces.jsonl files.\n")
    for index, (a, b) in enumerate(pairs):
        if index:
            print()
        print(f"### {a.name} → {b.name}\n")
        subset = [row for row in rows if row["opponent"] == a.name]
        print("| Family | Both | Terran | Zerg |\n|---|---|---|---|")
        table(subset, "family")
        print()
        print("| Replay ID | Control | Trial |\n|---|---|---|")
        for g in subset:
            flag = " !" if g["trial"] == "L" and g["control"] != "L" else ""
            print(f"| {g['game']} | {g['control_detail']} | {g['trial_detail']}{flag} |")


if __name__ == "__main__":
    paths = list(map(Path, sys.argv[1:]))
    if not paths or len(paths) % 2:
        sys.exit("Provide pairs of completed run directories, control first.")
    report(list(zip(paths[::2], paths[1::2])))
