"""Parity on one synthetic turn only, using temporary fixture weights."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))


class FixtureDeadlineTest(unittest.TestCase):
    def test_expired_rehearsal_stops_before_launching_another_worker(self):
        from unittest.mock import patch
        from proposal_budget import Deadline
        from proposal_comparison import rehearse
        from proposal_parity import capture
        from proposal_r02 import paired_probes
        from proposal_refit import replay
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch("time.monotonic", return_value=0):
            budget = Deadline(45)
        with patch("time.monotonic", return_value=45):
            for operation, args in ((capture, (None, None)), (paired_probes, (None, None)),
                                    (rehearse, (folder, None, None)), (replay, (None, folder, None))):
                with self.subTest(operation=operation), self.assertRaises(TimeoutError):
                    operation(*args, budget=budget)
        self.assertFalse(list(folder.iterdir()))


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class ProposalParityTest(unittest.TestCase):
    @classmethod
    def checkpoint(cls, **fields):
        folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        path = folder / "checkpoint.json"
        path.write_text(json.dumps(dict(source_id="fixture", datasets={"fixture": {}},
            plan_sha256="f"*64, epoch=1, rows=4, parent=None, ancestry=[], **fields)))
        return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    @classmethod
    def setUpClass(cls):
        from proposal_parity import capture
        cls.move = cls.checkpoint(format="synthetic_move_v1", move_bonus=2,
                                  input_schema="proposal_inputs_v1")
        cls.seats = capture(os.environ["GODOT"], cls.move)

    def test_original_format_matches_training_on_both_seats(self):
        from proposal_parity import check
        checkpoint = self.checkpoint(format="tactical_orders_v1", weights=[2] + [0]*18)
        report = check(os.environ["GODOT"], checkpoint)
        self.assertEqual(set(report), {"terran", "zerg"})
        for seat in report.values():
            self.assertEqual(seat["score"], 6)
            self.assertGreater(seat["simulations"], 0)
            self.assertEqual(seat["sha256"], checkpoint["sha256"])

    def test_registered_move_model_matches_every_legal_score_and_takes_first_tie(self):
        from proposal_parity import verify
        report = verify(self.move, self.seats)
        for side, row in self.seats.items():
            first = {}
            for action in row["inputs"]["legal_actions"]:
                if action["path"]:
                    first.setdefault(action["unit_id"], action)
            self.assertEqual(row["local"]["proposal"]["actions"], list(first.values()))
            self.assertEqual(report[side]["scores_checked"], 2 * len(row["inputs"]["legal_actions"]) + 3)

    def test_drift_fails_even_if_both_submit_the_same_illegal_order(self):
        from proposal_parity import verify
        with self.assertRaisesRegex(ValueError, "digest"):
            verify(dict(self.move, sha256="0"*64), self.seats)
        for reason, alter in [
            ("features", lambda row: row["trace"][0].update(features=[99])),
            ("score", lambda row: row["trace"][0].update(score=99)),
            ("score", lambda row: row["arena"]["proposal"].update(score=99)),
            ("checkpoint", lambda row: row["local"]["proposal"].update(format="other")),
            ("simulations", lambda row: row["local"].update(simulations=9999)),
            ("illegal", lambda row: [row[k]["submitted"][0].update(unit_id=-1) for k in ("arena", "local")]),
        ]:
            with self.subTest(reason=reason):
                seats = deepcopy(self.seats)
                alter(seats["zerg"])
                with self.assertRaisesRegex(ValueError, reason):
                    verify(self.move, seats)

    def test_submission_reports_rest_and_respects_publication_deadline(self):
        from proposal_parity import verify
        report = verify(self.move, self.seats)
        for seat in report.values():
            self.assertTrue(seat["early"]["early_submit"])
            self.assertEqual(seat["early"]["fallback"], "rest")
            self.assertFalse(seat["deadline"]["early_submit"])
            self.assertLessEqual(seat["deadline"]["completed_usec"], 100_000)
        for mode, reason, change in [
            ("early", "fallback", dict(fallback="")),
            ("early", "elapsed", dict(elapsed_usec=-1)),
            ("deadline", "deadline", dict(completed_usec=100_001)),
            ("deadline", "early", dict(early_submit=True)),
            ("local", "fallback", dict(fallback="rest")),
        ]:
            with self.subTest(mode=mode, reason=reason):
                seats = deepcopy(self.seats)
                seats["terran"][mode].update(change)
                with self.assertRaisesRegex(ValueError, reason):
                    verify(self.move, seats)

    def test_stale_descriptor_refused_by_public_check(self):
        from proposal_parity import check
        with self.assertRaisesRegex(ValueError, "digest"):
            check(os.environ["GODOT"], dict(self.move, sha256="0"*64))
