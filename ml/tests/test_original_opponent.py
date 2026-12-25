import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "hex-strategy-game/tools/check_original_opponent.py"
PAIR = ROOT / "docs/ai/original-opponent.json"


class OriginalOpponentTests(unittest.TestCase):
    def setUp(self):
        self.repeat = json.loads(PAIR.read_text())

    def verify(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(self.repeat))
            return subprocess.run([sys.executable, CHECK, PAIR, path], capture_output=True, text=True)

    def test_incompatible_rules_cannot_be_pooled(self):
        self.repeat["rules_version"] = "other"
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("incompatible rules", result.stderr)

    def test_matching_rules_alone_do_not_establish_a_mirrored_pair(self):
        self.repeat["games"].pop()
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("games", result.stderr)

    def test_elapsed_time_can_vary(self):
        self.repeat["wall_elapsed_ms"] = 500
        self.repeat["games"][0]["champion_search"]["elapsed_ms"] = 250
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
