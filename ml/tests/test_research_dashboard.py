"""Public dashboard summaries and loopback viewer. No execution or live queue."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
from research_controller import Controller
from research_dashboard import Dashboard


class DashboardTests(unittest.TestCase):
    def test_controller_snapshot_is_read_only_even_without_an_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dashboard = Dashboard(root=root)
            self.assertEqual(dashboard.summary()["mode"], "unavailable")
            self.assertFalse(list(root.iterdir()))
            controller = Controller(root)
            controller.queue(json.loads((ROOT / "docs/ai/research-plan.json").read_text()), "PRIVATE")
            self.assertEqual(dashboard.summary()["index"], "missing")
            controller.rebuild()
            self.assertEqual(dashboard.summary()["index"], "fresh")
            controller.start("PRIVATE")
            before = {p: p.read_bytes() for p in root.iterdir()}
            data = dashboard.summary()
            self.assertEqual(data["index"], "stale")
            self.assertEqual(data["mode"], "running")
            self.assertEqual(data["experiments"][0]["status"], "planned")
            self.assertEqual(data["resources"]["seconds"]["remaining"], 21600)
            self.assertNotIn("PRIVATE", json.dumps(data))
            self.assertEqual(before, {p: p.read_bytes() for p in root.iterdir()})
            (root / "queue.sqlite").write_bytes(b"broken")
            self.assertEqual(dashboard.summary()["index"], "unavailable")
            controller.rebuild()
            self.assertEqual(dashboard.summary()["index"], "fresh")
            (root / "queue.json").unlink()
            self.assertEqual(dashboard.summary()["mode"], "unavailable")
            self.assertFalse((root / "queue.json").exists())

    def test_unplayed_arm_is_closed_after_failed_comparison(self):
        from datetime import datetime, timezone
        from ml.tests.test_research_iteration import pair
        from ml.tests.test_research_resources import idle
        from research_resources import Admission, Request

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller = Controller(root)
            for plan in pair():
                controller.queue(plan, "fixture")
            admission = Admission(root, probe=idle, clock=lambda: datetime(2026, 12, 25, 22, tzinfo=timezone.utc))
            admission.reserve(Request("exp-control-a", "exp-control-a:1", 30, 16, 0))
            admission.finish("exp-control-a:1", seconds=15, games=1, failed=True)
            dashboard = Dashboard(root=root)
            self.assertEqual(dashboard.summary()["experiments"][1]["status"], "planned")
            self.assertEqual(dashboard.summary()["operations"]["pending_games"], "unknown")
            controller.iterate(dict(trial="exp-trial-a", finalize_failed=True))
            rows = dashboard.summary()["experiments"]
            self.assertEqual({r["id"]: r["status"] for r in rows},
                             {"exp-control-a": "invalidated", "exp-trial-a": "closed"})

    def test_weaknesses_include_only_the_verified_pairs_review_flags(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        from ml.tests.test_research_iteration import Fixture, pair
        from ml.tests.test_research_resources import idle
        from research_dashboard import Snapshot
        from research_resources import Admission, Request

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller = Fixture(root)
            controller.runs = {}
            admission = Admission(root, probe=idle, clock=lambda: datetime(2026, 12, 25, 22, tzinfo=timezone.utc))
            plans = pair()
            other_control = pair("other")[0]
            for plan in (*plans, other_control):
                controller.queue(plan, "fixture")
            for plan in (*plans, other_control):
                exp = plan["record"]["experiment_id"]
                admission.reserve(Request(exp, exp + ":1", 30, 16, 0))
                admission.finish(exp + ":1", seconds=15, games=16)
            controller.measure([other_control])
            review = controller.measure(plans)
            game = controller.report(review["trial"])["games"][0]["game_id"]
            finding = dict(experiment_id=review["trial"], game_id=game, finding="critical_tactical_failure")
            controller.iterate(dict(review, findings=[finding], tradeoffs="PRIVATE", regression_review="Failed"))

            with patch.object(Snapshot, "report", controller.report), patch.object(Snapshot, "replay", controller.replay):
                data = Dashboard(root=root, pairs=[("exp-control-a", "exp-trial-a")]).summary()
                self.assertEqual(data["weaknesses"]["blocking_findings"], [finding])
                self.assertCountEqual(data["weaknesses"]["blocks"], ["critical_tactical_failure", "regression_failed"])
                self.assertNotIn("PRIVATE", json.dumps(data))
                other = Dashboard(root=root, pairs=[("exp-control-other", "exp-trial-a")]).summary()
                self.assertEqual(other["weaknesses"]["blocks"], [])
                controller.runs["exp-trial-a"]["sha256"] = "0" * 64
                stale = Dashboard(root=root, pairs=[("exp-control-a", "exp-trial-a")]).summary()
                self.assertEqual(stale["weaknesses"], "unavailable")

    def test_known_screen_and_removed_replay(self):
        from ml.tests.test_research_league import screen
        with tempfile.TemporaryDirectory() as tmp:
            folder = screen(Path(tmp))
            roster = json.loads((ROOT / "docs/ai/research-league.json").read_text())
            roster["rules_version"] = json.loads((folder / "manifest.json").read_text())["rules_version"]
            dashboard = Dashboard(screens=[folder], roster=roster)
            data = dashboard.summary()
            self.assertEqual(data["league"]["leaderboard"][0]["opponents"]["balanced"]["draws"], 1)
            self.assertEqual(data["experiments"][0]["games"][0]["result"], "draw")
            self.assertIsNone(data["weaknesses"])
            for field in ("state_before", "terran_actions", "configuration", "traces.jsonl", tmp):
                self.assertNotIn(field, json.dumps(data))
            traces = folder / "traces.jsonl"
            target = folder.parent / "private.jsonl"
            traces.rename(target)
            traces.symlink_to(target)
            self.assertEqual(dashboard.summary()["experiments"][0]["status"], "unavailable")
            traces.unlink()
            data = dashboard.summary()
            self.assertEqual(data["experiments"][0]["status"], "unavailable")
            self.assertFalse(data["league"]["leaderboard"])

    @unittest.skipUnless(os.getenv("T20_SCREEN"), "requires original local T20 screen")
    def test_regression_opens_selected_turn_with_board_and_orders(self):
        root = Path(os.environ["T20_SCREEN"])
        screens = sorted(root.glob("exp-t20-*"))
        dashboard = Dashboard(screens=screens, pairs=[(p.name, p.name.replace("control", "selective"))
                                                    for p in screens if p.name.endswith("-control")])
        data = dashboard.summary()
        self.assertEqual(len(data["weaknesses"]["new_losses"]), 11)
        self.assertEqual(data["weaknesses"]["ranking"][0]["hypothesis"], "command_defense")
        loss = data["weaknesses"]["new_losses"][0]
        turn = dashboard.replay(*loss["trial"])[loss["first_difference"]["turn"]-1]
        self.assertTrue(turn["units"])
        self.assertTrue(turn["orders"])
        self.assertNotIn("state_before", json.dumps(data))

    def test_loopback_viewer_only_serves_selected_evidence(self):
        from http.client import HTTPConnection
        from threading import Thread
        from research_dashboard import viewer
        from ml.tests.test_research_league import screen
        with tempfile.TemporaryDirectory() as tmp, viewer(Dashboard(screens=[screen(Path(tmp))])) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(server.shutdown)
            def request(path, method="GET", **headers):
                client = HTTPConnection(*server.server_address, timeout=3)
                client.request(method, path, headers=headers)
                response = client.getresponse()
                body = response.read()
                client.close()
                return response.status, body
            base = server.prefix
            self.assertEqual(request("/summary.json")[0], 404)
            self.assertEqual(request(base+"summary.json", Host="remote.invalid")[0], 403)
            self.assertEqual(request(base+"summary.json", Origin="https://remote.invalid")[0], 403)
            self.assertEqual(request(base+"start", "POST")[0], 501)
            self.assertEqual(request(base+"resume")[0], 404)
            self.assertEqual(request(base+"../queue.json")[0], 404)
            self.assertEqual(request(base)[0], 200)
            status, data = request(base+"summary.json")
            self.assertEqual(status, 200)
            row = json.loads(data)["experiments"][0]
            path = base+"replay/"+row["id"]+"/"+row["games"][0]["id"]
            self.assertEqual(len(json.loads(request(path)[1])), 6)
            self.assertEqual(request(path.replace(row["id"], "exp-not-selected"))[0], 404)
            (Path(tmp)/row["id"]/"manifest.json").unlink()
            self.assertEqual(request(path)[0], 404)
