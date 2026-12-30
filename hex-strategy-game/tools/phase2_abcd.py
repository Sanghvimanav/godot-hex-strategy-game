"""Offline development comparison. Pass trusted settled arm directories in A B C D order."""
import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random
import subprocess
from statistics import fmean

from economy_transfer import SIDES
from full_game_dev import digest
from phase2_comparison import paired
from sentinel_screen import roster
from tactical_attempt import file_hash
from tactical_openings import opening, reserve


def require(condition):
    if not condition:
        raise ValueError("incompatible evidence")


def read(path):
    return json.loads(path.read_bytes())


def estimate(points):
    # Resample entire openings, using the same indices for every estimate.
    rng = Random(225)
    draws = sorted(fmean(rng.choices(points, k=6)) for _ in range(10000))
    return dict(mean=fmean(points), interval=[draws[249], draws[9749]], openings=points,
                leave_one_out=[fmean(points[:i] + points[i+1:]) for i in range(6)])


def checkpoint(descriptor, **expected):
    path = Path(descriptor["path"])
    require(file_hash(path) == descriptor["sha256"])
    model = read(path)
    require(all(model[k] == v for k, v in expected.items()))
    return model


def verify_projection(policy, model):
    """Require the exported projection itself, even for a rehashed descriptor."""
    from c0_value import SOURCE
    require(all(policy.get(k) == v for k, v in SOURCE.items()))
    weights, project = policy.get("weights"), model.get("project")
    require(isinstance(weights, dict) and isinstance(project, dict) and set(project) == {"weight", "bias"})
    for key in ("weight", "bias"):
        require(isinstance(project[key], list) and project[key] and project[key] == weights.get("project." + key))


def verify_replay_changes(original, revised):
    # Pin both contents and modes of the complete 2bc8bd3 → 20aa3d0 delta.
    # An allowlist of filenames alone would permit gameplay changes.
    require((original, revised) == ("2bc8bd3a3aa9143f73fc14d564489100bff0d7df",
                                    "20aa3d0ccdc657614e845832adb81685264d393e"))
    diff = subprocess.check_output(
        ["git", "--no-replace-objects", "diff-tree", "--raw", "-r", "--no-renames", "--no-abbrev",
         original + "^{commit}", revised + "^{commit}", "--"], stderr=subprocess.DEVNULL, text=True)
    require(diff.splitlines() == [
        ":100644 100644 0eca4af3d426e94b90c63cb4364209bdd316bfca fb343afa0b819215b861520d9e3ab4faf95f0660 "
        "M\thex-strategy-game/tools/c0_reply.py",
        ":100644 100644 b47792311c299b358377f73364a338162290567f fa3f7ae0800f2a2d2d88ca344e17a0e28fd47394 "
        "M\thex-strategy-game/tools/economy_transfer.py",
        ":100644 100644 d01d0d43c4936ec9551d588dbb8379e11960549b 83a736f141295becddce28f955324454edd3b835 "
        "M\thex-strategy-game/tools/tactical_six.py",
        ":100644 100644 4535baac4ab19fb329175dcae1c377d7ba5a6897 59510e556a6512c6abc6c18f271e6f200f99d751 "
        "M\tml/tests/test_c0_reply.py",
        ":100644 100644 adac666ada1eb4dff76194b91df790af34619b34 0eea2968c86db6c02934516b4f76862ef6a5a949 "
        "M\tml/tests/test_tactical_six.py",
    ])


def conditions(folders, revisions=None):
    if revisions:
        verify_replay_changes(*revisions)
    suite = read(folders[0] / "suite.json")
    require(suite["arms"] == ["A-policy", "B-logistic", "C-neural", "D-neural-reply"]
            and suite["budget_per_arm"] == [875, 24])
    cases = reserve([], suite["seeds"])
    require([c["family"] for c in cases] == ["deep_wing", "midfield"] * 3)
    recipe = dict(format="tactical_hex_v1", seed=225, rows=1000, optimizer="SGD", attention=True)
    policy = checkpoint(suite["policy"], epoch=1000, **recipe)
    checkpoint(suite["control"], epoch=200, **recipe)
    common = None
    for arm, folder in zip("ABCD", folders, strict=True):
        require(read(folder / "suite.json") == suite)
        plan = read(folder / "frozen.json")
        teacher = roster()["terran"]["vanguard_sentinel"]
        learned = dict(teacher, ablation=arm, settings=dict(teacher["settings"], proposal_checkpoint=suite["policy"]))
        teacher["settings"]["proposal_checkpoint"] = suite["control"]
        selection = dict(ablation=arm, checkpoint=suite["policy"], control=suite["control"])
        if arm == "B":
            checkpoint(plan["value"], format="tactical_position_value_v1")
        if arm == "C":
            neural = plan["value"]
            value = checkpoint(neural, format="c0_position_value_v1", policy_sha256=digest(policy))
            verify_projection(policy, value)
        if arm == "D":
            require(plan["value"] == neural)
            checkpoint(plan["reply"], format="c0_reply_v1")
        if arm != "A":
            selection["value"] = learned["settings"]["value_checkpoint"] = plan["value"]
        if arm == "D":
            selection["reply"] = learned["settings"]["reply_checkpoint"] = plan["reply"]
        require(selection == read(folder / "selection.json"))
        require(plan["roster"] == dict(learned=learned, vanguard_sentinel=teacher))
        require({k: plan[k] for k in selection} == selection)
        fixed = {k: v for k, v in plan.items() if k not in (*selection, "roster")}
        if revisions:
            expected = revisions[0] if arm in "AB" else revisions[1]
            require(fixed.pop("code_revision") == fixed.pop("rules_version") == expected)
        if common is None:
            common = fixed
            require(plan["seeds"] == suite["seeds"] and plan["openings_sha256"] == digest(cases)
                    and plan["max_turns"] == 60 and plan["seconds_cap"] == 875 and plan["game_cap"] == 12
                    and plan["purpose"] == "proposal_comparison" and plan["pool"] == "development"
                    and "value" not in plan and "reply" not in plan)
        require(common == fixed)
        receipt_path, = folder.glob("*-receipt.json")
        receipt = read(receipt_path)
        require(receipt["failed"] is False and receipt["games"] == 24 and 0 < receipt["seconds"] <= 875
                and receipt["checkpoint"] == suite["policy"]["sha256"])
        yield arm, folder, plan, receipt


def checked_games(folder, plan):
    report = read(folder / "reports.json")
    records = read(folder / "games.json")
    require(report["plan_sha256"] == digest(plan) and report["ablation"] == plan["ablation"]
            and report["verdict"] == "observed" and report["games"] == 12
            and report["pending"] == [] and report["failures"] == {}
            and report["timing"] == records["timing"])
    for key in ("checkpoint", "control", "value", "reply"):
        require(report.get(key+"_sha256") == plan.get(key, {}).get("sha256"))
    rows = records["games"]
    expected = [(seed, side) for seed in plan["seeds"] for side in SIDES]
    for (seed, side), game, result in zip(expected, rows, report["by_game"], strict=True):
        require((result["seed"], result["sentinel"]) == (seed, side) and game["side"] == side)
        require(game["family"] == opening(seed)["family"])
        command = result["command"]
        require(all(command[k] == game[k] for k in ("leader", "arrival", "rush", "first")))
        for raw, event in zip(game["events"], command["events"], strict=True):
            require(event["result"] in ("held", "departed", "killed", "censored")
                    and all(event[k] == raw[k] for k in ("defender", "entry", "rush", "result")))
        winner, reason = result["winner"], result["reason"]
        require(winner in (*SIDES, "") and game["reason"] == reason
                and reason in ("elimination", "command_hex_capture", "simultaneous_command_hex_capture", "turn_limit"))
        if reason == "turn_limit":
            require(not winner and game["turns"] == 60)
            outcome = "cap"
        else:
            outcome = "draw" if not winner else "win" if winner == side else "loss"
        require(game["result"] == outcome and game["score"] == dict(win=1, loss=0, draw=.5, cap=.5)[outcome])
    require(report["paired"] == paired(report["by_game"]))
    require(all(records[k] == report["paired"][k] for k in ("primary", "caps_as_losses")))
    return rows, report


def diagnostics(rows, report, receipt):
    cost = dict(charged_seconds=receipt["seconds"], charged_games=receipt["games"])
    for seat, key in (("learned", "challenger"), ("control", "control")):
        timing = report["timing"][seat]
        require(timing["decisions"] == sum(g["turns"] for g in rows))
        metrics = {k: timing[k] for k in ("decisions", "p95_ms", "maximum_ms")}
        for name in ("simulations", "interrupted", "overruns"):
            metrics[name] = sum(g[key][name] for g in rows)
        require(all(type(n) in (int, float) and n >= 0 for n in metrics.values()))
        cost[seat] = metrics

    arrivals = dict(early=Counter(), late=Counter(), none=0)
    for game, result in zip(rows, report["by_game"]):
        command = result["command"]
        leader = command["leader"]
        if leader == "none":
            arrivals["none"] += 1
        else:
            who = "both" if leader == "both" else "learned" if leader == game["side"] else "control"
            arrivals["early" if command["rush"] else "late"][who] += 1
    return dict(outcomes=Counter(g["result"] for g in rows), reasons=Counter(g["reason"] for g in rows),
                factions={side: fmean(g["score"] for g in rows if g["side"] == side) for side in SIDES},
                cost=cost, arrivals=arrivals, defense=report["paired"]["defense_by_faction"],
                critical_reviews=len(report["paired"]["critical_reviews"]))


def compare(folders, revisions=None):
    arms, contrasts = {}, {}
    for arm, folder, plan, receipt in conditions(folders, revisions):
        rows, report = checked_games(folder, plan)
        arms[arm] = diagnostics(rows, report, receipt)
        for name, cap in (("primary", .5), ("caps_as_losses", 0)):
            points = [cap if g["result"] == "cap" else g["score"] for g in rows]
            arms[arm][name] = estimate([fmean(points[i:i+2]) for i in range(0, 12, 2)])
            require(report["paired"][name] == {k: arms[arm][name][k] for k in ("mean", "interval")})
    for left, right in ("BA", "CA", "CB", "DC"):
        delta = contrasts[left+"-"+right] = {}
        for name in ("primary", "caps_as_losses"):
            diff = [a-b for a, b in zip(arms[left][name]["openings"], arms[right][name]["openings"])]
            delta[name] = estimate(diff)
    return dict(arms=arms, contrasts=contrasts, replay_transport_changed=bool(revisions),
                reply_verification_changed=bool(revisions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs=4)
    parser.add_argument("--replay-revisions", nargs=2, metavar=("AB_SHA", "CD_SHA"),
                        help="verify the reviewed replay transport and stun checks at the two frozen commits")
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.folders, args.replay_revisions), allow_nan=False, indent=2))
    except (KeyError, ValueError, OSError, TypeError, IndexError, subprocess.CalledProcessError):
        parser.error("incomplete or incompatible comparison evidence")
