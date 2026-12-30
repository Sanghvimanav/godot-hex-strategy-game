"""Synthetic visible orders, with no private observations."""
import sys
import unittest
from pathlib import Path

from ml.tests.test_phase2_value import evidence, pair
from tactical_openings import opening
from tactical_reservations import reserve_openings

PROJECT = Path(__file__).resolve().parents[2] / "hex-strategy-game"
sys.path.insert(0, str(PROJECT / "tools"))


class ReplyTest(unittest.TestCase):
    def test_visible_only_and_held_orders_never_train_model(self):
        from c0_reply import fit
        pools = {name: [opening(seed)["initial"]] for name, seed in
                 zip(("development", "diagnostic", "selection", "v22"), range(20011, 20015))}
        pools["training"] = [opening(i)["initial"] for i in range(10201, 10207)]
        reservation = reserve_openings(pools, dict(rehearsal=[], calibration=[], comparison=[], reserved=[]))
        train, held = [pair(10202)], [pair(10201), pair(10203, turns=3)]
        for trace in held[0]:
            state = trace["history"][0]["terran"]["state"]
            state["groups"] = [state["groups"][0], dict(state["groups"][1], units=[])]
            for uid in "456":
                del trace["history"][0]["terran"]["inputs"]["capabilities"][uid]
        model, report = fit(train, held, reservation, evidence=evidence(train, held))
        self.assertEqual(report["held"]["visible"], 21)
        self.assertEqual(report["held"]["hidden"], 3)
        self.assertEqual(report["held"]["accuracy"], 1.)
        self.assertEqual(len(report["held"]["per_game"]), 2)
        for trace in held[0]:
            trace["history"][0]["terran"]["played"][0]["action_key"] = "reload"
            trace["history"][0]["terran"]["inputs"]["capabilities"]["1"]["actions"]["reload"] = {"key": "reload"}
        other, changed = fit(train, held, reservation, evidence=evidence(train, held))
        self.assertEqual(model, other)
        self.assertAlmostEqual(changed["held"]["accuracy"], 5/6)

    def test_empty_reply_plan_requires_active_stun_on_every_visible_opponent(self):
        import hashlib
        import tempfile
        from c0_reply import verify_samples

        view = pair(10202)[0]["history"][0]["terran"]["state"]
        enemy = view["groups"][1]
        actor, other = enemy["units"][:2]
        stun = dict(kind="Stun", duration=1, pending_first_tick=False)
        actor.update(is_active=True, effects=[stun])
        enemy["units"] = [actor]
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "model"
            file.write_text('{"format":"c0_reply_v1"}')
            sha = hashlib.sha256(file.read_bytes()).hexdigest()
            descriptor = dict(path=str(file), sha256=sha)
            trace = dict(sha256=sha, evaluations=0, sample={}, width=1, pool_size=1, selected=[0])

            def check(**changes):
                turn = dict(reply=dict(trace, **changes), views=dict(terran=view))
                verify_samples(descriptor, [dict(challenger_group="terran", history=[turn])])

            check()
            for change in [dict(selected=[]), dict(selected=[1]), dict(width=0),
                           dict(pool_size=2), dict(sample=dict(unit_id=4)), dict(evaluations=1)]:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    check(**change)
            for effects in [[], [dict(stun, pending_first_tick=True)], [dict(stun, duration=0)],
                            [dict(stun, kind="Slow")]]:
                actor["effects"] = effects
                with self.subTest(effects=effects), self.assertRaises(ValueError):
                    check()
            actor["effects"] = [stun]
            enemy["units"].append(other)
            with self.assertRaises(ValueError):
                check()

    def test_engine_ranks_observed_actions_and_checks_samples(self):
        import hashlib
        import json
        import os
        import subprocess
        import tempfile
        if not os.environ.get("GODOT"):
            self.skipTest("needs imported Godot project")
        view = pair(10202)[0]["history"][0]["terran"]["state"]
        model = dict(format="c0_reply_v1", hidden=[[0.]*11 for _ in range(16)],
                     output=[[0.]*17 for _ in range(70)])
        model["hidden"][0][2] = 1.
        model["output"][47][1] = 2.  # reload, stationary
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "model"
            file.write_text(json.dumps(model))
            sha = hashlib.sha256(file.read_bytes()).hexdigest()
            script = Path(tmp) / "probe.gd"
            script.write_text("""extends SceneTree
const Reply = preload("res://src/battle/ai/c0_reply.gd")
func _initialize():
    var args = OS.get_cmdline_user_args()
    var view = JSON.parse_string(args[0])
    var model = JSON.parse_string(FileAccess.get_file_as_string(args[1]))
    var trace = {"sha256": args[2], "evaluations": 0, "sample": {}}
    var order = {"unit_id": 4, "action_key": "rest", "end_point": [-2,-1]}
    var pool = [{"actions": [order.duplicate()]}]
    order.action_key = "reload"
    pool.append({"actions": [order]})
    pool.append(pool[0])
    var indices = Reply.rank(view, pool, 2, model, trace)
    model.output[0][1] = INF
    var bad = Reply.rank(view, pool, 1, model, trace)
    print(JSON.stringify([indices, bad, trace], "", true, true))
    quit()
""")
            result = subprocess.run([os.environ["GODOT"], "--headless", "--log-file", Path(tmp)/"log",
                                     "--path", PROJECT, "--script", script, "--", json.dumps(view), file, sha],
                                    timeout=10, capture_output=True, text=True)
            self.assertNotIn("SCRIPT ERROR", result.stderr)
            indices, bad, trace = json.loads(result.stdout.strip().splitlines()[-1])
            self.assertEqual(indices, [1, 0])
            self.assertEqual(bad, [])
            self.assertEqual(trace["evaluations"], 1)
            from c0_reply import verify_samples
            descriptor = dict(path=str(file), sha256=sha)
            games = [dict(challenger_group="terran", history=[dict(reply=trace, views=dict(terran=view))])]
            verify_samples(descriptor, games)
            view["groups"][1]["units"][0]["health"] = 1
            with self.assertRaises(ValueError):
                verify_samples(descriptor, games)
