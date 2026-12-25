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

    def test_compare_rejects_inconsistent_record_manifest_and_traces(self):
        import json
        import tempfile
        import handwritten_arena as arena
        source = Path(__file__).resolve().parents[2] / "docs/ai/t06"
        plan = json.loads((source.parent / "t06-plan.json").read_text())
        name = plan["experiment_id"]
        manifest = json.loads((source / name / "manifest.json").read_text())
        traces = []
        for game in manifest["games"]:
            turns = game["turns_played"]
            history = []
            for i in range(turns):
                turn = {"terran_actions": [], "zerg_actions": []}
                for role in ("champion", "challenger"):
                    side = game[role + "_group"]
                    turn[side + "_search_simulations"] = game[role + "_search"]["simulations"] if i == 0 else 0
                history.append(turn)
            traces.append(dict(game_id=game["game_id"], winner_agent=game["winner_agent"],
                               history=history, decision_times_ms=[dict(terran=1, zerg=2)] * turns))
        record = arena.complete(arena.freeze(plan, manifest["code_revision"]), manifest, traces)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / name
            folder.mkdir()
            (folder.parent / "records").mkdir()
            def compare():
                (folder / "plan.json").write_text(json.dumps(plan))
                (folder / "manifest.json").write_text(json.dumps(manifest))
                (folder / "traces.jsonl").write_text("".join(json.dumps(t) + "\n" for t in traces))
                (folder.parent / "records" / (name + ".json")).write_text(json.dumps(record))
                return comparison.compare([folder])

            self.assertEqual(compare()["arms"][name]["challenger"]["simulations"], 40)
            for target, key, wrong in (
                (record, "experiment_id", "exp-swapped"),
                (record["frozen_conditions"], "code_revision", "git:" + "a" * 40),
                (manifest["champion_settings"], "own_max_plans", 5),
                (manifest["challenger_settings"], "selective_depth", True),
                (record["measurements"][0]["raw_metrics"]["challenger"], "decisions", 1),
                (traces[0]["history"][0], "terran_search_simulations", 99),
            ):
                with self.subTest(key=key):
                    previous = target.copy()
                    target[key] = wrong
                    with self.assertRaises(ValueError):
                        compare()
                    target.clear()
                    target.update(previous)
