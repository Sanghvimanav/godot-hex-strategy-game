"""Compare local handwritten arena runs against a matched control."""
import json
from pathlib import Path


def signature(actions):
    return tuple(sorted(json.dumps(action, sort_keys=True) for action in actions))


def changes(control, trial):
    fields = []
    if set(map(tuple, control["cells"])) != set(map(tuple, trial["cells"])):
        fields.append("cells")
    if set(map(signature, control["plans"])) != set(map(signature, trial["plans"])):
        fields.append("plans")
    if signature(control["choice"]) != signature(trial["choice"]):
        fields.append("choice")
    return fields


def matched_games(control, trial):
    for key in ("arena_suite_version", "map_profile", "preset", "champion_settings",
                "rules_version", "code_revision"):
        if control[key] != trial[key]:
            raise ValueError(f"incompatible {key}")
    keys = ("base_scenario_id", "scenario_seed", "challenger_group", "max_turns",
            "variation_seed", "variation_passes", "rotation_steps", "command_hexes", "hex_radius")

    def openings(manifest):
        return [[game[key] for key in keys] for game in manifest["games"]]

    if openings(control) != openings(trial):
        raise ValueError("unmatched openings")
    return zip(control["games"], trial["games"])


def compare(folders, godot=None):
    manifests = [json.loads((folder / "manifest.json").read_text()) for folder in folders]
    control = manifests[0]
    report = {"revision": control["code_revision"], "arms": {}}
    for folder, trial in zip(folders, manifests):
        record = json.loads((folder.parent / "records" / (folder.name + ".json")).read_text())
        if record["status"] != "completed":
            raise ValueError("unfinished experiment")
        arm = record["measurements"][0]["raw_metrics"].copy()
        arm["elapsed_seconds"] = record["pipeline"]["total_experiment_elapsed_seconds"]
        arm["terminations"] = trial["termination_counts"]
        arm["games"] = {}
        for baseline, game in matched_games(control, trial):
            arm["games"][game["game_id"]] = {
                "outcome": game["winner_agent"], "reason": game["termination_reason"],
                "turns": game["turns_played"],
                "changed": baseline["winner_agent"] != game["winner_agent"],
            }
        report["arms"][folder.name] = arm
    if godot:
        openings = []
        for folder, manifest in zip(folders, manifests):
            rows = read_openings(folder, manifest, godot)
            openings.append(rows)
            report["arms"][folder.name]["opening_changes"] = {
                key: delta for key, row in rows.items()
                if (delta := changes(openings[0][key], row))
            }
            report["arms"][folder.name]["opening_simulations"] = sum(row["work"] for row in rows.values())
    return report


def read_openings(folder, manifest, godot):
    import subprocess
    result = subprocess.run([
        godot, "--headless", "--log-file", str(folder / "openings.log"),
        "--path", str(Path(__file__).resolve().parents[1]), "res://tools/arena_openings.tscn",
        "--", str(folder / "manifest.json")
    ], capture_output=True, text=True, check=True, timeout=30)
    rows = [json.loads(line[8:]) for line in result.stdout.splitlines() if line.startswith("OPENING ")]
    traces = [json.loads(line) for line in (folder / "traces.jsonl").read_text().splitlines()]
    if len(rows) != len(manifest["games"]) or len(traces) != len(rows):
        raise ValueError("incomplete opening diagnostics")
    for game, row, trace in zip(manifest["games"], rows, traces):
        orders = trace["history"][0][game["challenger_group"] + "_actions"]
        if row["id"] != game["game_id"] or signature(row["choice"]) != signature(orders):
            raise ValueError("opening does not reproduce live decision")
    return {row["id"]: row for row in rows}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+", help="completed run directories, control first")
    parser.add_argument("--godot", help="also compare common opening decisions outside timed runs")
    args = parser.parse_args()
    print(json.dumps(compare([run.resolve() for run in args.runs], args.godot), indent=2))
