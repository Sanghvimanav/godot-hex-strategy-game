"""Public pilot preview and audit. No real execution or schedule."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
from research_controller import Controller
import research_pilot as pilot


class PilotTests(unittest.TestCase):
    def test_dry_run_freezes_matched_smoke_without_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "private"
            plans = pilot.preview(Controller(root))
            self.assertFalse(root.exists())
            self.assertEqual([p["budget"]["games"] for p in plans], [2, 16, 16])
            controller = Controller(root)
            for plan in plans:
                controller.queue(plan, "fixture only")
            self.assertEqual(len(controller.status()["experiments"]), 3)

    def test_reply_diversity_requires_four_reply_slots(self):
        for plan in pilot.preview(Controller(Path("unused"))):
            seats, _ = pilot.match(plan)
            self.assertEqual([s["replies"] for s in seats.values()], [4, 4])

    def test_restart_cannot_expand_pilot_allocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller = Controller(root)
            plans = pilot.preview(controller)
            for plan in plans:
                controller.queue(plan, "fixture")
            self.assertEqual(pilot.allocation(Controller(root)), (34, 1560))
            plan = plans[1]
            plan["record"]["experiment_id"] = "exp-unapproved-arm"
            controller.queue(plan, "unexpected additional work")
            with self.assertRaises(ValueError):
                pilot.allocation(Controller(root))

    def test_followup_is_linked_and_recalibrated_from_completed_pair(self):
        predecessor = dict(outcome="inconclusive", link="exp-p140-trial-distinct-threats:1")
        plans = pilot.preview(Controller(Path("unused")), predecessor)
        self.assertEqual(plans[1]["iteration"]["predecessor"], predecessor["link"])
        self.assertEqual([p["seconds_per_game"] for p in plans], [4, 4])

    def closed_pilot(self):
        import copy
        import json
        from unittest.mock import Mock

        index = json.loads((pilot.ROOT / "docs/ai/pilot140/audit.json").read_text())
        first = dict(outcome="inconclusive", blocks=[], link="first")
        second = dict(outcome="inconclusive", blocks=["stopped"])
        controller = Mock()
        plans = pilot.preview(controller) + pilot.preview(controller, first)
        experiments, events, reports = {}, [], {}
        controller.status.side_effect = lambda: copy.deepcopy(dict(mode="stopped", experiments=experiments, events=events))
        controller.report.side_effect = reports.__getitem__
        at = "2026-12-26T03:32:00+00:00"

        def add(action, **fields):
            events.append(dict(action=action, at=at, **fields))

        add("start", mode="running")
        for plan in plans[1:] + plans[:1]:
            exp = plan["record"]["experiment_id"]
            attempt = exp + ":1"
            experiments[exp] = dict(plan=plan, attempt_id=attempt)
            row = index["arms"][attempt]
            games = [dict(game_id=key, replay=value) for key, value in row["receipts"].items()]
            drill = exp == "exp-p140-stop"
            reports[exp] = dict(games=games, sha256=row["manifest"],
                                record=dict(status="invalidated" if drill else "completed"))
            add("reserve", experiment=exp, attempt=attempt, day=index["daily"]["day"], since=at,
                seconds=plan["budget"]["compute_seconds"], games=row["launches"], incremental_usd=0)
            if drill:
                worker = dict(experiment_id=exp, attempt_id=attempt, retry=False)
                terran = games[0]["game_id"]
                zerg = terran.replace("terran", "zerg")
                add("recovery", **worker, data=dict(kind="assigned", worker="local", games=[terran, zerg]))
                add("usage", attempt=attempt, games=1)
                receipt = dict(game_id=terran, sha256=games[0]["replay"], outcome="win")
                add("recovery", **worker, data={"kind": "artifact", "class": "trace", "sha256": receipt["sha256"]})
                add("recovery", **worker, data=dict(kind="progress", results={terran: receipt}))
                add("usage", attempt=attempt, games=2)
                add("stop", mode="stopped")
            else:
                for n in range(1, 17):
                    add("usage", attempt=attempt, games=n)
            add("finish", attempt=attempt, failed=drill, seconds=row["seconds"], games=row["launches"])
            if exp == "exp-p140-trial-distinct-threats":
                add("iteration", experiment_id=exp, decision=first)
        add("iteration", experiment_id="exp-p140-trial-joint-edits", decision=second)
        add("recovery", **worker, data=dict(kind="interrupted", results={}))
        add("resume", mode="running")
        add("recovery", **worker, data=dict(kind="acknowledged_failure", pending=[zerg]))
        add("stop", mode="stopped")
        return controller, events, index

    def test_closed_pilot_requires_every_settlement(self):
        controller, events, index = self.closed_pilot()
        self.assertEqual(pilot.audit(controller), index)
        events.remove(next(e for e in events if e["action"] == "finish" and not e["failed"]))
        with self.assertRaises(ValueError):
            pilot.audit(controller)

    def test_drill_requires_ordered_interruption_and_retirement(self):
        controller, events, _ = self.closed_pilot()
        original = events.copy()
        start = next(i for i, e in enumerate(events) if e.get("attempt") == "exp-p140-stop:1")
        for i in range(start, len(original)):
            with self.subTest(deleted=i - start), self.assertRaises(ValueError):
                events[:] = original[:i] + original[i + 1:]
                pilot.audit(controller)
            if i > start:
                with self.subTest(swapped=i - start), self.assertRaises(ValueError):
                    events[:] = original
                    events[i - 1], events[i] = events[i], events[i - 1]
                    pilot.audit(controller)
        events[:] = original
        events.insert(-1, dict(events[-2], data=dict(kind="returned", results={})))
        with self.assertRaises(ValueError):
            pilot.audit(controller)

    def test_drill_rejects_wrong_missing_or_retained_seat(self):
        controller, events, _ = self.closed_pilot()
        events[-2]["data"]["pending"] = ["different"]
        with self.assertRaises(ValueError):
            pilot.audit(controller)
        controller, _, _ = self.closed_pilot()
        controller.report("exp-p140-stop")["games"][0]["game_id"] = "different"
        with self.assertRaises(ValueError):
            pilot.audit(controller)

    def test_command_refuses_uninitialized_journal_without_writing(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, pilot.__file__, tmp], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_archived_manifests_cover_every_paired_receipt(self):
        import hashlib
        import json
        from experiment_records import validate_record

        folder = Path(__file__).resolve().parents[2] / "docs/ai/pilot140"
        index = json.loads((folder / "audit.json").read_text())
        expected = {"exp-p140-stop:1"}
        expected.update(f"exp-p140-{arm}-{flag}:1" for flag in ("distinct-threats", "joint-edits")
                        for arm in ("control", "trial"))
        self.assertEqual(set(index["arms"]), expected)
        self.assertEqual(index["outcomes"], ["inconclusive", "inconclusive"])
        self.assertEqual(index["daily"], dict(day="2026-12-25",
                                              games=dict(used=66, reserved=0, remaining=9934),
                                              seconds=dict(used=201, reserved=0, remaining=21399),
                                              incremental_usd=dict(used=0, reserved=0, remaining=0)))
        verified = set()
        for attempt, row in index["arms"].items():
            verified.update(row["receipts"].values())
            if attempt == "exp-p140-stop:1":
                self.assertIsNone(row["manifest"])
                self.assertEqual(set(row["receipts"]), {"medic_hold-s152162-challenger-terran"})
                continue
            exp = attempt.split(":")[0]
            data = (folder / (exp + ".json")).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), row["manifest"])
            record = validate_record(json.loads(data)["record"])
            self.assertEqual(record["experiment_id"], exp)
            self.assertEqual(record["status"], "completed")
            self.assertEqual(record["frozen_conditions"]["rules_version"], pilot.SHA)
            self.assertEqual(row["receipts"], {r["description"]: r["reference"] for r in record["raw_evidence"]})
        self.assertEqual(len(verified), 65)
        self.assertEqual(index["verified"], len(verified))
