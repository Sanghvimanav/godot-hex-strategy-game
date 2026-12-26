"""Iteration through the public queue and verified report/replay boundary."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
sys.path.insert(0, str(TOOLS))
from research_controller import Controller
from handwritten_arena import identity


def pair(name="a", stage="smoke", direction="defense", count=16):
    plan = json.loads((ROOT / "docs/ai/research-plan.json").read_text())
    source = "arena-v4-other-public-openings"
    seeds = next(d["seeds"] for d in json.loads((TOOLS / "known_datasets.json").read_text())["datasets"]
                 if d["source_id"] == source)
    revision = plan["control_revision"]
    plan.update(opponents=["balanced@" + revision], metric="match_score",
                success="Gain at least two points", failure="Below two points",
                budget=dict(games=count, compute_seconds=3000, usd=0),
                seconds_per_game=1, stop_points=[count], allow_retry=False)
    plan["record"]["data_sources"][0]["source_id"] = source
    frozen = plan["record"]["frozen_conditions"]
    frozen.update(rules_version=revision[4:], fixture_or_seed_source=source,
                  seeds=seeds[:count//2], challenger=identity(dict(name="trial", own=4, replies=4)),
                  handwritten_evaluator=identity(dict(name="balanced", own=4, replies=4)))
    frozen["execution"]["decision_time_budget_ms"] = 5000
    plan["record"]["experiment_id"] = "exp-trial-" + name
    baseline = deepcopy(plan)
    baseline["record"]["experiment_id"] = "exp-control-" + name
    baseline["record"]["frozen_conditions"].update(code_revision=revision,
        challenger=identity(dict(name="baseline", own=4, replies=4)))
    plan["iteration"] = dict(control=baseline["record"]["experiment_id"], stage=stage,
                             direction=direction, approach=name, activity="weakness", target_pp=2)
    return baseline, plan


class Fixture(Controller):
    """Stand in for completed local Arena results without running a game."""
    def measure(self, plans, outcome="challenger"):
        for plan in plans:
            exp = plan["record"]["experiment_id"]
            sha = hashlib.sha256(exp.encode()).hexdigest()
            self.link_evidence(exp, exp + ":1", "arena:" + sha, "fixture")
            games = []
            for seed in plan["record"]["frozen_conditions"]["seeds"]:
                for side in ("terran", "zerg"):
                    games.append(dict(game_id=f"game-{seed}-{side}", pair_id=str(seed), scenario_seed=seed,
                        base_scenario_id="worker_screen", challenger_group=side,
                        champion_group="zerg" if side == "terran" else "terran",
                        winner_agent=outcome if "iteration" in plan else "draw", valid=True,
                        termination_reason="elimination", turns_played=1, max_turns=12, variation_seed=1,
                        variation_passes=1, rotation_steps=0, command_hexes={}, hex_radius=4, start_sha256="a"*64))
            self.runs[exp] = dict(record=dict(plan["record"], status="completed"), games=games, sha256=sha)
        return dict(trial=exp, replays={}, findings=[], tradeoffs="No material declines.", regression_review="Passed")

    def report(self, exp):
        return self.runs[exp]

    def replay(self, exp, game):
        g = next(g for g in self.runs[exp]["games"] if g["game_id"] == game)
        action = dict(action_key="move", path=[1])
        turn = dict(turn=1, terran_actions=[action] if "trial" in exp else [], zerg_actions=[],
                    command_hex_capture_completed=dict(terran=False, zerg=False))
        return dict(game_id=game, pair_id=g["pair_id"], winner_agent=g["winner_agent"], history=[turn],
                    decision_times_ms=[dict(terran=50, zerg=50)])


class IterationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.controller = Fixture(Path(tmp.name))
        self.controller.runs = {}

    def test_freeze_rejects_unmatched_control_or_undeclared_exception(self):
        control, trial = pair()
        self.controller.queue(control, "reference")
        for changes in (dict(target_pp=1), dict(stage="development"), dict(control="exp-unknown")):
            with self.assertRaises(ValueError):
                self.controller.queue(dict(trial, iteration=dict(trial["iteration"], **changes)), "trial")
        self.controller.queue(trial, "trial")
        self.assertEqual(len(self.controller.status()["experiments"]), 2)

    @unittest.skipUnless(os.getenv("T20_SCREEN"), "needs private T20 screen")
    def test_cli_preserves_historical_negative_and_recommends_bounded_diagnosis(self):
        review = self.controller.root / "review.json"
        review.write_text(json.dumps({"t20_screen": os.environ["T20_SCREEN"]}))
        command = [sys.executable, str(TOOLS / "research_controller.py"), "--root",
                   str(self.controller.root), "iterate", str(review)]
        for _ in range(2):
            decision = json.loads(subprocess.check_output(command))
            self.assertEqual(decision["outcome"], "negative")
            self.assertEqual(len(decision["new_losses"]), 11)
            self.assertEqual(decision["next_action"], "review_replays")
            self.assertEqual(decision["recommendation"]["games"], 16)
            self.assertEqual(len(decision["evidence"]), 8)
            self.assertEqual(decision["maturity"], "Experimental")
        state = self.controller.rebuild()
        self.assertEqual(len(state["events"]), 1)
        self.assertFalse(state["experiments"])
        self.assertNotIn(os.environ["T20_SCREEN"], json.dumps(state))

    def run_pair(self, plans, outcome="challenger"):
        for plan in plans:
            self.controller.queue(plan, "frozen comparison")
        return self.controller.measure(plans, outcome)

    def test_gain_and_insufficient_resolution_are_separate_from_run_status(self):
        review = self.run_pair(pair())
        gain = self.controller.iterate(review)
        self.assertEqual((gain["outcome"], gain["maturity"]), ("gain", "Experimental"))
        self.assertEqual(gain["next_action"], "independent_check")
        self.assertEqual(gain["uncertainty"]["openings"], 8)
        self.assertEqual(gain["recommendation"]["games"], 64)
        self.assertEqual(Controller(self.controller.root).iterate(review), gain)
        review = self.run_pair(pair("b", direction="forecast"), "unresolved")
        result = self.controller.iterate(review)
        self.assertEqual(result["outcome"], "inconclusive")
        self.assertIsNone(result["uncertainty"]["se_pp"])
        self.assertFalse(result["owner_review"])

    def test_replays_and_plateaus_are_local_to_one_question(self):
        parent = None
        for index in range(1, 11):
            plans = pair("p" + str(index))
            plans[1]["record"]["hypothesis"] = f"Change the retreat cutoff by {index}"
            spec = plans[1]["iteration"]
            if parent:
                spec["predecessor"] = parent
            if index >= 4:
                spec["reassessment"] = "Test earlier retreat cutoffs."
            review = self.run_pair(plans, "champion")
            with self.assertRaises(ValueError):
                self.controller.iterate(review)
            review["replays"] = {g["game_id"]: "Unprotected command hex" for g in self.controller.report(review["trial"])["games"]}
            decision = self.controller.iterate(review)
            self.assertEqual(decision["outcome"], "negative")
            parent = decision["link"]
            if index in (3, 5, 10):
                self.assertEqual(decision["next_action"], {3: "reassess", 5: "change_approach", 10: "pause_direction"}[index])
            if index == 1:
                retry = pair("retry")
                retry[1]["record"]["hypothesis"] = plans[1]["record"]["hypothesis"]
                retry[1]["iteration"].update(predecessor=parent, approach="p1")
                self.controller.queue(retry[0], "control")
                with self.assertRaises(ValueError):
                    self.controller.queue(retry[1], "no new evidence")
        extra = pair("extra")
        extra[1]["iteration"].update(predecessor=parent, reassessment="New threshold")
        self.controller.queue(extra[0], "control")
        with self.assertRaises(ValueError):
            self.controller.queue(extra[1], "paused")
        other = self.controller.iterate(self.run_pair(pair("other", direction="forecast")))
        self.assertEqual(other["outcome"], "gain")

    def test_no_recommendation_when_daily_capacity_exhausted(self):
        from research_resources import Admission, Conditions, Request
        review = self.run_pair(pair())
        self.controller.start("local fixture")
        ledger = Admission(self.controller.root, probe=lambda: Conditions(True, False, True, True))
        ledger.reserve(Request("other", "other:1", 1, 10000, 0))
        ledger.finish("other:1", seconds=1, games=10000)
        decision = self.controller.iterate(review)
        self.assertIsNone(decision["recommendation"])
        self.assertIn("daily_games", decision["blocks"])
        self.assertEqual(decision["activity_targets"]["weakness"], 40)

    def test_only_the_screened_winner_can_use_fresh_cases_and_prepare_review(self):
        parent = None
        for stage, count in (("smoke", 16), ("development", 64), ("screening", 256), ("validation", 1000)):
            plans = pair(stage, stage=stage, count=count)
            spec = plans[1]["iteration"]
            spec.update(approach="defend")
            if parent:
                spec["predecessor"] = parent
                for plan in plans:
                    name = "fresh-" + stage
                    plan["record"]["frozen_conditions"].update(
                        seeds=list(range(990000+count, 990000+count+count//2)), fixture_or_seed_source=name)
                    source = plan["record"]["data_sources"][0]
                    source.update(source_id=name)
                    if stage == "validation":
                        plan["pool"] = "validation"
                        source["role"] = "unfamiliar_evaluation"
            self.controller.queue(plans[0], "baseline")
            if stage == "validation":
                changed = deepcopy(plans[1])
                changed["record"]["frozen_conditions"]["code_revision"] = "git:" + "d"*40
                with self.assertRaises(ValueError):
                    self.controller.queue(changed, "switched winner")
            review = self.run_pair(plans)
            if count >= 256:
                for game in self.controller.report(review["trial"])["games"][count//8:]:
                    game["winner_agent"] = "draw"
            result = self.controller.iterate(review)
            parent = result["link"]
            if stage == "development":
                self.assertEqual(result["maturity"], "Promising")
        self.assertEqual(result["maturity"], "Validated")
        self.assertTrue(result["owner_review"])
        self.assertIn("rollback", result["pr_draft"])
        self.assertEqual(len(result["pr_draft"]["evidence"]), 8)
        self.assertIsNone(result["recommendation"])
        self.assertEqual(len(result["retired_to_development"]), 500)
        self.assertEqual(self.controller.status()["mode"], "idle")

    def test_efficiency_exception_needs_measured_time_savings_and_review(self):
        plans = pair()
        plans[1]["iteration"].update(exception="efficiency", target_pp=1, min_savings_ms=10)
        review = self.run_pair(plans)
        decision = self.controller.iterate(review)
        self.assertEqual(decision["outcome"], "inconclusive")
        self.assertIn("exception_not_met", decision["blocks"])
        review = self.run_pair(pair("unsafe", direction="focus"))
        review["findings"] = [dict(experiment_id=review["trial"], finding="critical_tactical_failure",
                                   game_id=self.controller.report(review["trial"])["games"][0]["game_id"])]
        rejected = self.controller.iterate(review)
        self.assertEqual(rejected["outcome"], "rejected")
        self.assertFalse(rejected["promotion_ready"])

    def test_no_self_certification_or_reuse_after_a_large_gain(self):
        review = self.run_pair(pair())
        with self.assertRaises(ValueError):
            self.controller.iterate(dict(review, promotion_ready=True))
        decision = self.controller.iterate(review)
        control, trial = pair("repeat", stage="development", count=64)
        trial["iteration"].update(predecessor=decision["link"], approach="a")
        for plan in (control, trial):
            plan["record"]["frozen_conditions"].update(seeds=list(range(980000, 980032)),
                                                        fixture_or_seed_source="new")
            plan["record"]["data_sources"][0]["source_id"] = "new"
        self.controller.queue(control, "new control")
        changed = deepcopy(trial)
        changed["record"]["frozen_conditions"]["seeds"][0] = 17539
        with self.assertRaises(ValueError):
            self.controller.queue(changed, "relabelled known seed")
        changed = deepcopy(trial)
        changed["iteration"].update(target_pp=1, exception="efficiency", min_savings_ms=1)
        with self.assertRaises(ValueError):
            self.controller.queue(changed, "changed criterion")

    def test_failed_review_and_unequal_work_cannot_advance(self):
        plans = pair()
        self.controller.queue(plans[0], "baseline")
        widened = deepcopy(plans[1])
        widened["record"]["frozen_conditions"]["challenger"] = identity(dict(name="wide", own=8, replies=4))
        with self.assertRaises(ValueError):
            self.controller.queue(widened, "unequal work")
        review = self.run_pair(plans)
        decision = self.controller.iterate(dict(review, regression_review="Failed"))
        self.assertEqual(decision["outcome"], "rejected")
        self.assertIn("regression_failed", decision["blocks"])

    def test_terminal_failure_frees_direction_without_retry_or_gain(self):
        from datetime import datetime, timezone
        from research_resources import Admission, Conditions, Request

        controller = Controller(self.controller.root)
        controller.start("fixture")
        ledger = Admission(controller.root, probe=lambda: Conditions(True, False, True, True),
                           clock=lambda: datetime(2026, 5, 1, 17, tzinfo=timezone.utc))
        previous = None
        for i, failed in enumerate(("control", "trial")):
            plans = pair(failed)
            if previous:
                plans[1]["iteration"]["predecessor"] = previous
            for plan in plans:
                controller.queue(plan, "measurement")
            exp = plans[i]["record"]["experiment_id"]
            review = dict(trial=plans[1]["record"]["experiment_id"], finalize_failed=True)
            with self.assertRaises(ValueError):
                controller.iterate(review)
            ledger.reserve(Request(exp, exp + ":1", 60, 16, 0))
            ledger.finish(exp + ":1", seconds=10, games=1, failed=True)
            decision = controller.iterate(review)
            self.assertEqual(controller.iterate(review), decision)
            self.assertEqual(decision["outcome"], "inconclusive")
            self.assertEqual(decision["blocks"], [failed + "_failed"])
            self.assertIsNone(decision["recommendation"])
            self.assertFalse(decision["owner_review"])
            previous = decision["link"]
            other = plans[1-i]["record"]["experiment_id"]
            self.assertEqual(ledger.check(Request(other, other + ":1", 60, 16, 0)), "comparison_closed")

    def test_each_pending_direction_requires_its_own_unplayed_control(self):
        baseline, trial = pair()
        self.controller.queue(baseline, "control")
        self.controller.queue(trial, "comparison")
        _, other = pair("independent", direction="forecast")
        other["iteration"]["control"] = baseline["record"]["experiment_id"]
        with self.assertRaisesRegex(ValueError, "already claimed"):
            self.controller.queue(other, "reuse pending arm")

    def test_reserved_validation_openings_cannot_leak_into_development(self):
        validation, _ = pair("reserved")
        validation["pool"] = "validation"
        validation["record"]["data_sources"][0].update(source_id="reserved", role="unfamiliar_evaluation")
        validation["record"]["frozen_conditions"].update(fixture_or_seed_source="reserved",
                                                         seeds=list(range(910000,910008)))
        self.controller.queue(validation, "independent validation")
        development, _ = pair("development")
        development["record"]["frozen_conditions"]["seeds"][0] = 910002
        with self.assertRaisesRegex(ValueError, "pending validation"):
            self.controller.queue(development, "overlapping development")

    def test_unmeasurable_comparison_cannot_claim_direction(self):
        baseline, trial = pair()
        for plan in (baseline, trial):
            plan["stop_points"] = [8, 16]
        self.controller.queue(baseline, "control")
        with self.assertRaisesRegex(ValueError, "one stop"):
            self.controller.queue(trial, "unsupported execution")
