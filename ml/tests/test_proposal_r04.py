"""Plan and rehearsal checks for the matched proposal slot ablation."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from ml.tests.test_tactical_corpus import synthetic_corpus


class SlotPlanTest(unittest.TestCase):
    def test_r04_freezes_three_slot_controls_and_cannot_be_activated(self):
        from proposal_r04 import r04_plan, rehearse_r04
        record = json.loads(json.dumps(r04_plan()))
        self.assertEqual(record["status"], "planned")
        self.assertEqual(record["measurements"], [])
        frozen = record["frozen_conditions"]
        self.assertEqual(frozen["representation"]["question_id"], "R04")
        self.assertEqual(frozen["controls"]["slots"], ["enabled", "disabled"])
        self.assertEqual(frozen["controls"]["models"], ["A", "B", "C0"])
        self.assertEqual(frozen["limits"]["measured_games"], 0)
        self.assertEqual(frozen["controls"]["diagnostics"]["unfinished"], "unresolved")
        frozen["limits"]["measured_games"] = 2
        with self.assertRaisesRegex(ValueError, "plan"):
            rehearse_r04(record, None, None, None)


class WholeGameSlotTest(unittest.TestCase):
    def setUp(self):
        self.make_games()

    def make_games(self, matching=False):
        from full_game_dev import digest
        from sentinel_screen import roster

        self.opening = {"fixture": "synthetic-slot"}
        self.checkpoints = {name: digest(["fixture", name]) for name in ("A", "B", "C0")}
        sentinel = roster()
        self.games = []
        self.applied = {}
        for model, checkpoint in self.checkpoints.items():
            for side, other in (("terran", "zerg"), ("zerg", "terran")):
                for slot in ("enabled", "disabled"):
                    run = f"{model}-{side}-{slot}"
                    planner = sentinel[side]["vanguard_sentinel"]
                    controls = dict(
                        model=model, slot=slot, challenger_group=side, champion_group=other,
                        checkpoint_sha256=checkpoint, planner_sha256=digest(planner),
                        opponent_sha256=digest(sentinel[other]["vanguard_sentinel"]),
                        budget_ms=planner["identity"]["deadline_ms"],
                        proposal_sha256=checkpoint if slot == "enabled" else None)
                    history = []
                    self.applied[run] = []
                    state = digest(self.opening)
                    turns = 2 if matching or slot == "enabled" else 3
                    for number in range(1, turns + 1):
                        after = digest(["shared" if matching else run, number])
                        record = dict(run_id=run, turn=number, controls=controls.copy(),
                                      before=state, after=after, terminal=number == turns,
                                      decision_sha256=digest(["orders", run, number]))
                        self.applied[run].append(record)
                        history.append(dict(source="live", run_id=run, turn=number,
                                            applied_sha256=digest(record),
                                            controls=controls.copy(), before=state, after=after,
                                            terminal=number == turns))
                        state = after
                    self.games.append(dict(
                        source="synthetic_live_game", run_id=run, model=model,
                        challenger_group=side, slot=slot, seed=17, opening_sha256=digest(self.opening),
                        controls=controls, status="terminal", turns=turns, history=history))

    def check(self, games):
        from proposal_r04 import validate_synthetic_slot_games
        validate_synthetic_slot_games(games, seed=17, opening=self.opening,
                                      checkpoints=self.checkpoints, applied_by_run=self.applied)

    def test_independent_games_can_diverge_and_finish_at_different_turns(self):
        self.check(self.games[::-1])

    def test_requires_each_model_seat_and_slot_once(self):
        for games in (self.games[:-1], self.games[::2], self.games + self.games[:1],
                      self.games[:-1] + self.games[:1]):
            with self.assertRaises(ValueError):
                self.check(games)
        self.checkpoints["C0"] = self.checkpoints["A"]
        with self.assertRaises(ValueError):
            self.check(self.games)

    def test_disabled_decisions_on_enabled_history_are_not_a_game(self):
        enabled, disabled = self.games[:2]
        disabled.update(turns=enabled["turns"], history=deepcopy(enabled["history"]))
        for turn in disabled["history"]:
            turn.update(controls=disabled["controls"].copy())
        with self.assertRaises(ValueError):
            self.check(self.games)
        disabled["run_id"] = enabled["run_id"]
        with self.assertRaises(ValueError):
            self.check(self.games)

    def test_independent_runs_can_match_state_for_state(self):
        self.make_games(matching=True)
        self.check(self.games)

    def test_relabeling_identical_transitions_is_not_independent_play(self):
        self.make_games(matching=True)
        enabled, disabled = self.games[:2]
        disabled["history"] = [
            dict(turn, run_id=disabled["run_id"], controls=disabled["controls"].copy())
            for turn in enabled["history"]]
        with self.assertRaises(ValueError):
            self.check(self.games)

    def test_applied_turns_must_match_decision_and_transition_once(self):
        from full_game_dev import digest

        enabled, disabled = self.games[:2]
        run = disabled["run_id"]
        records = self.applied[run]
        original = records[1]
        for replacement in ([], [original, original], [records[0]],
                            [self.applied[enabled["run_id"]][1]],
                            [dict(original, decision_sha256=self.checkpoints["A"])]):
            self.applied[run] = records[:1] + replacement + records[2:]
            with self.assertRaises(ValueError):
                self.check(self.games)

        # Even a matching reference cannot excuse a conflicting transition.
        self.applied[run] = records
        original["after"] = self.checkpoints["B"]
        disabled["history"][1]["applied_sha256"] = digest(original)
        with self.assertRaises(ValueError):
            self.check(self.games)

    def test_requires_opening_chain_and_explicit_disabled_evidence_through_terminal(self):
        for index, field in ((0, "before"), (1, "controls"), (1, "run_id"),
                             (2, "terminal"), (2, "after")):
            games = deepcopy(self.games)
            del games[1]["history"][index][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(games)
        del self.games[1]["history"][1]["controls"]["proposal_sha256"]
        with self.assertRaises(ValueError):
            self.check(self.games)

    def test_rejects_unmatched_controls_even_when_all_turns_agree(self):
        for field, value in dict(budget_ms=1, checkpoint_sha256=self.checkpoints["B"],
                                 planner_sha256=self.checkpoints["A"], champion_group="terran",
                                 opponent_sha256=self.checkpoints["C0"],
                                 proposal_sha256=self.checkpoints["A"]).items():
            games = deepcopy(self.games)
            game = games[1]
            game["controls"][field] = value
            for turn in game["history"]:
                turn["controls"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(games)

    def test_rejects_mixed_or_incomplete_games(self):
        for change in (dict(seed=18), dict(opening_sha256=self.checkpoints["A"]),
                       dict(status="turn_limit"), dict(source="decision_replay"),
                       dict(control={}), dict(history=[]), dict(turns=2), dict(run_id="")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check([self.games[0], dict(self.games[1], **change), *self.games[2:]])

    def test_rejects_switched_controls_and_broken_history(self):
        enabled, disabled = self.games[:2]
        for change in (dict(source="replay"), dict(control={}), dict(run_id=enabled["run_id"]),
                       dict(turn=1), dict(before=enabled["history"][0]["after"]),
                       dict(terminal=True), dict(controls=enabled["controls"]),
                       dict(controls=dict(disabled["controls"], budget_ms=1)),
                       dict(controls=dict(disabled["controls"], proposal_sha256=self.checkpoints["A"]))):
            games = deepcopy(self.games)
            games[1]["history"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check(games)
        enabled["history"][-1]["controls"]["proposal_sha256"] = None
        with self.assertRaises(ValueError):
            self.check(self.games)


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class SlotReplayTest(unittest.TestCase):
    def test_each_model_replays_both_seats_without_scoring_caps(self):
        from proposal_r04 import r04_plan, rehearse_r04
        from research_controller import Controller
        from research_dashboard import Dashboard
        godot = os.environ["GODOT"]
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "simulation"
        controller = Controller.new_simulation(folder)
        with (folder / "verify.log").open("w") as log:
            corpus = synthetic_corpus(folder, godot, log)
        record = r04_plan()
        report = rehearse_r04(record, godot, folder, corpus)
        self.assertEqual(report["experiment_id"], record["experiment_id"])
        self.assertEqual(set(report["models"]), {"A", "B", "C0"})
        for model in report["models"].values():
            counts = model["counts"]
            self.assertEqual(counts["decisions"], 2)
            self.assertEqual(counts["proposed"], 2)
            self.assertEqual(counts["fallback"], 0)
            self.assertEqual(counts["direct"] + counts["indirect"] + counts["unchanged"], 2)
            self.assertLessEqual(counts["inserted"], 2)
            self.assertLessEqual(counts["pruned"], 2)
            self.assertEqual(set(model["seats"]), {"terran", "zerg"})
            for row in model["seats"].values():
                self.assertGreater(row["legal_count"], 3)
                self.assertGreater(row["work"]["simulations"], 0)
                self.assertGreater(row["disabled"]["simulations"], 0)
            self.assertTrue(Path(model["replay"]["path"]).is_file())
            self.assertIsNone(model["full_game_score"])
            probes = model["diagnostics"]
            self.assertEqual(probes["decisions"], 10)
            self.assertEqual(probes["changed"] + probes["unchanged"], 10)
            self.assertEqual(sum(probes["effects"].values()), probes["changed"])
            self.assertEqual(set(probes["effects"]), {"beneficial", "harmful", "neutral", "unresolved"})
            self.assertEqual(len(probes["pairs"]), 5)
            for fact, pair in probes["pairs"].items():
                for position in ("before", "after"):
                    row = pair[position]
                    if row["enabled"] == row["disabled"]:
                        self.assertEqual(row["effect"], "unchanged")
                    elif not all(outcome["termination_reason"] for outcome in row["outcomes"]):
                        self.assertEqual(row["effect"], "unresolved")
        self.assertEqual(record["measurements"], [])

        dashboard = Dashboard(root=folder)
        before = controller.status()
        preview = dashboard.slot_preview(record, report)
        self.assertEqual(preview["id"], record["experiment_id"])
        self.assertEqual(preview["report"]["question_id"], "R04")
        self.assertEqual(preview["report"]["record_status"], "planned")
        self.assertEqual(preview["slots"], ["enabled", "disabled"])
        self.assertNotIn(str(folder), json.dumps(preview))
        for name in ("A", "B", "C0"):
            path = Path(report["models"][name]["replay"]["path"])
            self.assertEqual(preview["models"][name]["replay_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        with self.assertRaises(ValueError):
            dashboard.slot_preview(record, dict(report, experiment_id="exp-other"))
        path.write_bytes(b"stale")
        with self.assertRaises(ValueError):
            dashboard.slot_preview(record, report)
        self.assertEqual(controller.status(), before)
