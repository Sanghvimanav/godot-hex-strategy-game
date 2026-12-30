"""Synthetic saved reports only. These tests never launch an Arena worker."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))

from full_game_dev import digest
from phase2_comparison import paired
from sentinel_screen import roster
from tactical_calibration import freeze


def save(path, data):
    path.write_text(json.dumps(data, sort_keys=True))


class MatchedComparison(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.arms = [self.root / arm for arm in "ABCD"]
        seeds = [20002, 20003, 20004, 20014, 20005, 20015]

        def model(name, **fields):
            path = self.root / name
            save(path, fields)
            return dict(path=str(path), sha256=digest(fields))

        policy = dict(format="tactical_hex_v1", seed=225, optimizer="SGD", rows=1000, attention=True)
        policy.update(epoch_unit="optimizer_updates", weights={"project.weight": [[1.]], "project.bias": [0.]})
        suite = dict(seeds=seeds, policy=model("policy", epoch=1000, **policy),
                     control=model("control", epoch=200, **policy), budget_per_arm=[875, 24],
                     arms=["A-policy", "B-logistic", "C-neural", "D-neural-reply"],
                     allocation_sha256="a"*64)
        logistic = model("logistic", format="tactical_position_value_v1")
        neural = model("neural", project=dict(weight=[[1.]], bias=[0.]), format="c0_position_value_v1", policy_sha256=suite["policy"]["sha256"])
        reply = model("reply", format="c0_reply_v1")
        for folder in self.arms:
            folder.mkdir()
            arm = folder.name
            save(folder / "suite.json", suite)
            selection = dict(ablation=arm, checkpoint=suite["policy"], control=suite["control"])
            if arm != "A":
                selection["value"] = logistic if arm == "B" else neural
            if arm == "D":
                selection["reply"] = reply
            save(folder / "selection.json", selection)
            plan = freeze("a"*40, "synthetic", "4.6.test", seeds, 875)
            plan.update(selection, pool="development", purpose="proposal_comparison")
            teacher = roster()["terran"]["vanguard_sentinel"]
            learned = dict(teacher, ablation=arm, settings=dict(teacher["settings"], proposal_checkpoint=suite["policy"]))
            for name in ("value", "reply"):
                if name in selection:
                    learned["settings"][name+"_checkpoint"] = selection[name]
            teacher["settings"]["proposal_checkpoint"] = suite["control"]
            plan["roster"] = dict(learned=learned, vanguard_sentinel=teacher)
            save(folder / "frozen.json", plan)
            rows, games = [], []
            for i, seed in enumerate(seeds):
                for side in ("terran", "zerg"):
                    # A splits every swap. B sweeps the first one. C caps. D wins all.
                    winner = {"A": "terran", "B": side if i == 0 else "terran", "C": "", "D": side}[arm]
                    result = "cap" if not winner else "win" if winner == side else "loss"
                    reason = "turn_limit" if not winner else "elimination"
                    command = dict(leader="none", rush=False, arrival=None, first={}, events=[])
                    if i == 0 and arm == "D" and side == "terran":
                        command.update(leader="zerg", rush=True, arrival=5, first={"zerg": 5},
                                       events=[dict(defender="terran", entry=5, rush=True, result="killed")])
                    rows.append(dict(seed=seed, sentinel=side, reason=reason, winner=winner, command=command))
                    work = dict(simulations=10, interrupted=0, overruns=0)
                    games.append(dict(side=side, result=result, reason=reason, turns=60 if not winner else 6,
                                      score={"cap": .5, "win": 1, "loss": 0}[result], challenger=work,
                                      control=work, family="midfield" if i % 2 else "deep_wing", **command))
            timing = dict(decisions=720 if arm == "C" else 72, p95_ms=40, maximum_ms=40)
            report = dict(ablation=arm, plan_sha256=digest(plan), verdict="observed", games=12, pending=[],
                          failures={}, by_game=rows, paired=paired(rows), timing=dict(learned=timing, control=timing))
            for name in selection.keys() - {"ablation"}:
                report[name+"_sha256"] = selection[name]["sha256"]
            save(folder / "reports.json", report)
            save(folder / "games.json", dict(games=games, timing=report["timing"],
                                             primary=report["paired"]["primary"],
                                             caps_as_losses=report["paired"]["caps_as_losses"]))
            save(folder / "test-receipt.json", dict(games=24, seconds=300, failed=False,
                                                   checkpoint=suite["policy"]["sha256"]))

    def analyze(self, *options):
        return subprocess.run([sys.executable, TOOLS / "phase2_abcd.py", *options, *self.arms],
                              cwd=TOOLS.parents[1], env=self.env, capture_output=True, text=True)

    def test_rehashed_projection_cannot_replace_frozen_weights(self):
        model = json.loads((self.root / "neural").read_bytes())
        before = digest(model)
        model["project"]["weight"][0][0] += 1
        save(self.root / "neural", model)
        for folder in self.arms:
            for path in folder.glob("*.json"):
                path.write_text(path.read_text().replace(before, digest(model)))
        self.assertNotEqual(self.analyze().returncode, 0)

    def test_openings_are_matched_before_resampling(self):
        process = self.analyze()
        self.assertEqual(process.returncode, 0, process.stderr)
        data = json.loads(process.stdout)
        self.assertFalse(data["replay_transport_changed"])
        self.assertFalse(data["reply_verification_changed"])
        self.assertEqual(data["arms"]["A"]["primary"]["interval"], [.5, .5])
        effects = data["contrasts"]
        self.assertEqual(effects["B-A"]["primary"], dict(mean=1/12, interval=[0, .25],
                         openings=[.5, 0, 0, 0, 0, 0], leave_one_out=[0, .1, .1, .1, .1, .1]))
        self.assertEqual(effects["C-A"]["primary"]["mean"], 0)
        self.assertEqual(effects["C-B"]["primary"]["mean"], -1/12)
        self.assertEqual(effects["D-C"]["primary"]["mean"], .5)
        self.assertEqual(effects["D-C"]["caps_as_losses"]["mean"], 1)

    def reject_change(self, name, change):
        path = self.arms[-1] / (name + ".json")
        data = json.loads(path.read_bytes())
        original = path.read_bytes()
        change(data)
        save(path, data)
        process = self.analyze()
        path.write_bytes(original)
        self.assertNotEqual(process.returncode, 0, name)
        self.assertEqual(process.stdout, "")
        self.assertNotIn(str(self.root), process.stderr)

    def test_incompatible_conditions_cannot_be_pooled(self):
        self.reject_change("suite", lambda x: x.update(allocation_sha256="f"*64))
        self.reject_change("selection", lambda x: x.update(value=x["reply"]))
        self.reject_change("frozen", lambda x: x["roster"]["learned"]["identity"].update(deadline_ms=6000))
        self.reject_change("test-receipt", lambda x: x.update(failed=True))
        save(self.root / "reply", {})
        self.assertNotEqual(self.analyze().returncode, 0)

    def test_reports_must_bind_complete_openings_and_verified_outcomes(self):
        self.reject_change("reports", lambda x: x.update(pending=[20002]))
        self.reject_change("reports", lambda x: x["by_game"][0].update(seed=20003))
        self.reject_change("reports", lambda x: x["by_game"][0].update(sentinel="zerg"))
        self.reject_change("reports", lambda x: x.update(reply_sha256="d"*64))
        self.reject_change("games", lambda x: x["games"][0].update(score=0))
        self.reject_change("games", lambda x: x["games"].pop())

    def test_only_aggregates_are_published(self):
        process = self.analyze()
        self.assertEqual(process.returncode, 0, process.stderr)
        for private in (str(self.root), "20002", "a"*40, "sha256", "seed"):
            self.assertNotIn(private, process.stdout)
        arms = json.loads(process.stdout)["arms"]
        self.assertEqual(arms["A"]["factions"]["terran"], 1)
        self.assertEqual(arms["A"]["factions"]["zerg"], 0)
        self.assertEqual(arms["C"]["outcomes"], {"cap": 12})
        self.assertEqual(arms["D"]["arrivals"], {"early": {"control": 1}, "late": {}, "none": 11})
        self.assertEqual(arms["D"]["defense"]["learned"]["terran"]["early"], {"opportunities": 1, "killed": 1})
        self.assertEqual(arms["D"]["cost"]["control"]["simulations"], 120)
        self.assertEqual(arms["D"]["cost"]["learned"]["p95_ms"], 40)
        self.assertEqual(arms["D"]["cost"]["charged_seconds"], 300)

    def test_inconsistent_diagnostics_are_rejected(self):
        self.reject_change("games", lambda x: x["games"][0].update(family="midfield"))
        self.reject_change("games", lambda x: x["games"][0]["events"].clear())
        self.reject_change("games", lambda x: x["primary"].update(mean=0))

    def test_only_the_declared_replay_change_can_separate_ab_from_cd(self):
        original = "2bc8bd3a3aa9143f73fc14d564489100bff0d7df"
        revised = "20aa3d0ccdc657614e845832adb81685264d393e"
        transport_only = "9f7ba5b00403768045a87407e2f34aa1900f193b"

        def bind(folder, revision):
            plan = json.loads((folder / "frozen.json").read_bytes())
            plan.update(code_revision=revision, rules_version=revision)
            save(folder / "frozen.json", plan)
            report = json.loads((folder / "reports.json").read_bytes())
            save(folder / "reports.json", dict(report, plan_sha256=digest(plan)))

        for folder in self.arms:
            bind(folder, original if folder.name in "AB" else revised)
        self.assertNotEqual(self.analyze().returncode, 0)
        for folder in self.arms[2:]:
            bind(folder, transport_only)
        self.assertNotEqual(self.analyze("--replay-revisions", original, transport_only).returncode, 0)
        for folder in self.arms[2:]:
            bind(folder, revised)
        reviewed = self.analyze("--replay-revisions", original, revised)
        # A shallow checkout must fail closed when it cannot inspect the commits.
        if any(subprocess.run(["git", "cat-file", "-e", rev], cwd=TOOLS, env=self.env,
                              capture_output=True).returncode for rev in (original, revised)):
            self.assertNotEqual(reviewed.returncode, 0)
            self.assertEqual(reviewed.stdout, "")
            return
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        self.assertTrue(json.loads(reviewed.stdout)["replay_transport_changed"])
        self.assertTrue(json.loads(reviewed.stdout)["reply_verification_changed"])
        self.assertNotIn(revised, reviewed.stdout)
        bind(self.arms[1], revised)
        self.assertNotEqual(self.analyze("--replay-revisions", original, revised).returncode, 0)
