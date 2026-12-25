from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import arena_comparison as comparison


class ArenaComparisonTest(unittest.TestCase):
    def test_reordering_is_not_a_new_proposal(self):
        shot = [{"unit_id": 2, "action_key": "shoot", "end_point": [3, 0]}]
        original = {"plans": [[], shot], "cells": [[0, 0]], "choice": shot}
        changed = dict(original, plans=[shot, []], choice=[])
        self.assertEqual(comparison.changes(original, changed), ["choice"])
        replaced = dict(changed, plans=[[], [{"unit_id": 1}]])
        self.assertEqual(comparison.changes(original, replaced), ["plans", "choice"])

    def test_mismatched_opening_rejected_even_with_same_seed(self):
        import json
        file = Path(__file__).resolve().parents[2] / "docs/ai/t06/exp-t06-handwritten/manifest.json"
        manifest = json.loads(file.read_text())
        trial = json.loads(file.read_text())
        trial["games"][1]["variation_seed"] += 1
        with self.assertRaises(ValueError):
            comparison.matched_games(manifest, trial)

    def test_first_different_order_ends_the_common_history(self):
        hold = {"terran_actions": [], "zerg_actions": []}
        moved = dict(hold, zerg_actions=[{"unit_id": 2}])
        self.assertEqual(comparison.common_turns([hold] * 3, [hold, moved, hold]), 2)
