"""Phase 1 matched insertion diagnostics."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))


class ProposalE05Test(unittest.TestCase):
    def test_count_one_joint_cycle_even_when_actor_order_changes(self):
        from proposal_e05 import cycles
        def turn(a, b):
            return {"terran_actions": [{"unit_id": 1, "cell": a}, {"unit_id": 2}],
                    "zerg_actions": [{"unit_id": 3, "cell": b}]}
        history = [turn(1, 3), turn(2, 3)] + [turn(1, 4), turn(2, 3)] * 3
        history[4] = turn(1, 4)
        history[4]["terran_actions"].reverse()
        self.assertEqual(cycles(history), [dict(start=2, end=8, period=2)])
        self.assertEqual(cycles([turn(0, 0)] * 6), [dict(start=1, end=6, period=1)])

    @unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
    def test_rehearsal_pairs_verify_and_report_winning_displacement(self):
        import hashlib
        import json
        import subprocess
        import tempfile
        from proposal_e05 import report
        from tactical_openings import opening
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "fixture.json"
        path.write_text(json.dumps(dict(format="tactical_orders_v1", weights=[1]+[0]*10+[1]+[0]*7,
            source_id="fixture", datasets={"fixture": {}}, plan_sha256="f"*64,
            epoch=1, rows=4, parent=None, ancestry=[])))
        game = Path(__file__).resolve().parents[2] / "hex-strategy-game"
        def run(request, name):
            req = root / (name + ".json")
            req.write_text(json.dumps(request))
            out = root / (name + "-out.json")
            subprocess.run([os.environ["GODOT"], "--path", str(game), "--headless",
                            "res://tools/proposal_e05.tscn", "--", req, out], check=True, timeout=45, env=dict(os.environ, HOME=str(root)))
            return json.loads(out.read_text())
        deployment = opening(20001)
        deployment["cells"] = [u["cell"] for u in deployment.pop("initial")["groups"][0]["units"]]
        for slot in ("disabled", "last", "protected"):
            request = dict(slot=slot, mode="rehearse", seed=20001, map_profile="proposal_comparison_v1",
                           deployment=deployment, checkpoint=dict(path=str(path),
                           sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            pair = run(request, slot)
            self.assertEqual(run(dict(request, mode="recheck", record=pair), slot+"-replay"), {"verified": True})
            result = report(pair)
            self.assertEqual(result["interception"]["displaced_win"], slot == "last")
            self.assertEqual(result["interception"]["won"], slot != "last")
            self.assertEqual(result["decisions"], 2)
            for game_record in pair["games"]:
                row, = game_record["history"]
                beam = row["insertion"]
                self.assertEqual(len(beam["before"]), 4)
                self.assertEqual(len(beam["after"]), 4)
                # Pruning frees work for a fifth path after insertion. Ranking
                # cannot serve as the list used to identify a displaced plan.
                side = game_record["challenger_group"]
                ranked = [p["actions"] for p in row["proposals"][side]["plans"]]
                self.assertEqual(len(ranked), 5)
                self.assertEqual(sum(team not in beam["after"] for team in ranked), 1)
                self.assertEqual(beam["before"] == beam["after"],
                                 slot == "disabled" or not row["learned"]["replaced"])
