"""Compare local handwritten arena runs against a matched control."""
import json
from pathlib import Path

from handwritten_arena import verified_metrics, records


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


def opening(game):
    keys = ("base_scenario_id", "scenario_seed", "max_turns", "variation_seed",
            "variation_passes", "rotation_steps", "command_hexes", "hex_radius")
    return [game[key] for key in keys]


def verify_pair(first, second):
    if (first["start_sha256"] != second["start_sha256"] or opening(first) != opening(second)
            or first["challenger_group"] != second["champion_group"]
            or second["challenger_group"] != first["champion_group"]):
        raise ValueError("Unmatched starts")


def matched_games(control, trial):
    for key in ("arena_suite_version", "map_profile", "preset", "champion_settings",
                "rules_version", "code_revision"):
        if control[key] != trial[key]:
            raise ValueError(f"incompatible {key}")

    def openings(manifest):
        return [(game["challenger_group"], opening(game)) for game in manifest["games"]]

    if openings(control) != openings(trial):
        raise ValueError("unmatched openings")
    return zip(control["games"], trial["games"])


def common_turns(control, trial):
    for index, (a, b) in enumerate(zip(control, trial)):
        if any(a[k] != b[k] for k in ("terran_actions", "zerg_actions")):
            return index + 1
    return min(len(control), len(trial))


def compare(folders, godot=None):
    manifests = [json.loads((folder / "manifest.json").read_text()) for folder in folders]
    control = manifests[0]
    report = {"revision": control["code_revision"], "arms": {}}
    for folder, trial in zip(folders, manifests):
        record = json.loads((folder.parent / "records" / (folder.name + ".json")).read_text())
        if record["status"] != "completed":
            raise ValueError("unfinished experiment")
        records.validate_record(record)
        plan = json.loads((folder / "plan.json").read_text())
        if record["experiment_id"] != folder.name or record["frozen_conditions"]["plan"] != plan:
            raise ValueError("wrong experiment or plan")
        traces = [json.loads(line) for line in (folder / "traces.jsonl").read_text().splitlines()]
        arm = verified_metrics(record, trial, traces)
        if arm != record["measurements"][0]["raw_metrics"]:
            raise ValueError("record does not match measured totals")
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
        baseline = None
        for folder, manifest in zip(folders, manifests):
            rows, histories = read_decisions(folder, manifest, godot)
            if baseline is None:
                baseline, reference = rows, histories
            arm = report["arms"][folder.name]
            arm["offline_simulations"] = sum(row["work"] for row in rows.values())
            arm["common_turns"] = 0
            arm["changes"] = {}
            for game, history in histories.items():
                count = common_turns(reference[game], history)
                arm["common_turns"] += count
                for turn in range(1, count + 1):
                    key = (game, turn)
                    delta = changes(baseline[key], rows[key])
                    if delta:
                        arm["changes"][f"{game}/{turn}"] = delta
    return report


def read_decisions(folder, manifest, godot):
    import subprocess
    result = subprocess.run([
        godot, "--headless", "--log-file", str(folder / "proposals.log"),
        "--path", str(Path(__file__).resolve().parents[1]), "res://tools/arena_proposals.tscn",
        "--", str(folder)
    ], capture_output=True, text=True, check=True, timeout=30)
    rows = [json.loads(line[9:]) for line in result.stdout.splitlines() if line.startswith("PROPOSAL ")]
    decisions = {(row["id"], row["turn"]): row for row in rows}
    histories = {}
    for line in (folder / "traces.jsonl").read_text().splitlines():
        trace = json.loads(line)
        histories[trace["game_id"]] = trace["history"]
    if len(rows) != sum(game["turns_played"] for game in manifest["games"]):
        raise ValueError("incomplete decision diagnostics")
    for game in manifest["games"]:
        for turn, record in enumerate(histories[game["game_id"]], 1):
            orders = record[game["challenger_group"] + "_actions"]
            row = decisions[game["game_id"], turn]
            if signature(row["choice"]) != signature(orders):
                raise ValueError("replay does not reproduce live decision")
    return decisions, histories


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+", help="completed run directories, control first")
    parser.add_argument("--godot", help="also compare common decisions outside timed runs")
    args = parser.parse_args()
    print(json.dumps(compare([run.resolve() for run in args.runs], args.godot), indent=2))
