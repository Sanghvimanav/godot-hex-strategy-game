"""Synthetic examples for the offline Phase 3 proposal format."""

import json
import subprocess
import sys
import unittest

from ml.phase3_inputs import validate_manifest


def proposal():
    return {
        "parent_sha256": "a1" * 32,
        "source_revision": "b2" * 20,
        "opponent_sha256s": ["c3" * 32, "d4" * 32],
        "search": {"width": 4, "reply_width": 4},
        "replay": "verify_every_game",
        "seeds": [17, 23],
        "training_source": "new_self_play_only",
        "families": {
            "train": ["opening-1", "opening-2"],
            "familiar": ["opening-3"],
            "fresh": ["opening-4"],
            "sealed": ["opening-5"],
        },
        "caps": {"games": 24, "worker_seconds": 1800, "spend_usd": 0},
        "capped_games": "exclude",
    }


class Phase3InputsTest(unittest.TestCase):
    def test_requires_frozen_inputs(self):
        self.assertEqual(validate_manifest(proposal()), [])
        for field, bad in [
            ("parent_sha256", "latest"),
            ("parent_sha256", "g" * 64),
            ("source_revision", "deadbee"),
            ("source_revision", "0" * 40),
            ("opponent_sha256s", ["current"]),
            ("opponent_sha256s", []),
            ("seeds", [True]),
            ("seeds", [5, 5]),
            ("seeds", []),
            ("search", {"width": 4, "reply_width": "auto"}),
            ("search", {"width": 0, "reply_width": 4}),
            ("search", dict(proposal()["search"], adaptive=True)),
            ("replay", "optional"),
        ]:
            with self.subTest(field=field, bad=bad):
                errors = validate_manifest({**proposal(), field: bad})
                self.assertIn(field, [error["field"] for error in errors])

    def test_only_new_self_play_on_disjoint_families(self):
        pools = proposal()["families"]
        for split in pools:
            for other in pools:
                if split != other:
                    overlapping = {**pools, split: pools[other]}
                    self.assertTrue(validate_manifest(dict(proposal(), families=overlapping)))
            for bad in [[], [" "], [None], ["duplicate"] * 2]:
                self.assertTrue(validate_manifest(
                    dict(proposal(), families={**pools, split: bad})))
        for source in ("historical_20000", "human", "familiar", "fresh", "sealed"):
            self.assertTrue(validate_manifest(dict(proposal(), training_source=source)))
        self.assertTrue(validate_manifest(dict(proposal(), extra_training_data="sealed")))

    def test_requires_explicit_bounded_caps_and_exclusion(self):
        for field in proposal():
            incomplete = proposal()
            del incomplete[field]
            with self.subTest(missing=field):
                self.assertTrue(validate_manifest(incomplete))
        for key, bad in [
            ("games", 25), ("games", 0), ("games", True),
            ("worker_seconds", 1801), ("worker_seconds", -1), ("worker_seconds", 1.5),
            ("spend_usd", 1), ("spend_usd", False), ("spend_usd", -1),
        ]:
            with self.subTest(key=key, bad=bad):
                caps = {**proposal()["caps"], key: bad}
                self.assertTrue(validate_manifest(dict(proposal(), caps=caps)))
        self.assertTrue(validate_manifest(dict(proposal(), capped_games="draw")))

    def test_cli_reads_only_stdin_and_reports_json_errors(self):
        valid = json.dumps(proposal())
        for payload, success in [
            (valid, True),
            (json.dumps(dict(proposal(), source_revision="0" * 40)), False),
            ("{", False),
            ("null", False),
            (json.dumps(dict(proposal(), replay="skip")), False),
            ('{"replay":"skip",' + valid[1:], False),
        ]:
            with self.subTest(payload=payload):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", "ml.phase3_inputs"],
                    input=payload, text=True, capture_output=True,
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)
                errors = json.loads(result.stdout)["errors"]
                self.assertEqual(bool(errors), not success)
                for error in errors:
                    self.assertTrue(error["field"])
                    self.assertTrue(error["error"])
