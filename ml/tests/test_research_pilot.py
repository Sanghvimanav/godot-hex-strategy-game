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

    def test_audit_cannot_certify_unsettled_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = Controller(Path(tmp))
            for item in pilot.preview(controller):
                controller.queue(item, "fixture")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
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
        verified = set()
        for attempt, row in index["arms"].items():
            if attempt == "exp-p140-stop:1":
                self.assertIsNone(row["manifest"])
                self.assertEqual(len(row["receipts"]), 1)
                continue
            exp = attempt.split(":")[0]
            data = (folder / (exp + ".json")).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), row["manifest"])
            record = validate_record(json.loads(data)["record"])
            self.assertEqual(record["experiment_id"], exp)
            self.assertEqual(record["status"], "completed")
            self.assertEqual(record["frozen_conditions"]["rules_version"], pilot.SHA)
            self.assertEqual(row["receipts"], {r["description"]: r["reference"] for r in record["raw_evidence"]})
            verified.update(row["receipts"].values())
        self.assertEqual(len(verified), 64)
