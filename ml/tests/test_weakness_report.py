"""Recorded T20 orders through the public report/replay interface."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hex-strategy-game/tools"))
from weakness_report import report


class ReplayFixture:
    def __init__(self):
        self.runs = {}
        self.traces = {}
        for arm in ("control", "selective"):
            data = json.loads((ROOT / f"docs/ai/t20/retreat-{arm}.json").read_text())
            exp = data["source"]
            record = json.loads((ROOT / f"docs/ai/t20/records/{exp}.json").read_text())
            games = []
            self.runs[exp] = dict(record=record, games=games)
            for case in data["games"]:
                family, seed, _, side = case["id"].split("-")
                result = "challenger" if case["winner"] == side else "champion"
                game = dict(game_id=case["id"], pair_id=family+"-"+seed, scenario_seed=case["seed"],
                            base_scenario_id=family, challenger_group=side, champion_group="terran",
                            winner_agent=result, valid=True, termination_reason=case["reason"],
                            turns_played=len(case["orders"]), max_turns=12, variation_seed=1,
                            variation_passes=1, rotation_steps=0, command_hexes={}, hex_radius=4,
                            start_sha256="b"*64, replay="a"*64)
                games.append(game)
                history = [dict(turn=i, terran_actions=t["terran"], zerg_actions=t["zerg"],
                                command_hex_capture_completed=dict(terran=False, zerg=False))
                           for i, t in enumerate(case["orders"], 1)]
                if case["reason"] == "command_hex_capture":
                    history[-1]["command_hex_capture_completed"][case["winner"]] = True
                self.traces[exp, case["id"]] = dict(game_id=case["id"], pair_id=game["pair_id"],
                    winner_agent=result, history=history, decision_times_ms=[dict(zerg=50, terran=80)]*len(history))

    def report(self, exp):
        return self.runs[exp]

    def replay(self, exp, game):
        return self.traces[exp, game]


class WeaknessReportTests(unittest.TestCase):
    def setUp(self):
        self.source = ReplayFixture()
        self.control, self.trial = self.source.runs
        self.pairs = [(self.control, self.trial)]
        self.worker = "worker_screen-s630004-challenger-zerg"

    def test_links_first_revealed_divergence_without_publishing_orders(self):
        result = report(self.pairs, controller=self.source)
        self.assertEqual(len(result["new_losses"]), 3)
        loss = result["new_losses"][1]
        self.assertEqual(loss["control"], [self.control, self.worker])
        self.assertEqual(loss["trial"], [self.trial, self.worker])
        self.assertEqual(loss["first_difference"], dict(turn=3, changed_orders=["zerg"]))
        self.assertEqual(loss["termination"], "command_hex_capture")
        self.assertIsNone(loss["cause"])
        for field in ("action_key", "state_before", "end_point", "unit_id", "configuration"):
            self.assertNotIn(field, json.dumps(result))

    def test_rejects_unmatched_or_unsafe_evidence(self):
        run = self.source.runs[self.trial]
        trace = self.source.traces[self.trial, self.worker]
        for row, key, value in (
            (run["record"], "status", "invalidated"),
            (run["record"]["frozen_conditions"], "rules_version", "other"),
            (run["games"][1], "start_sha256", "c"*64),
            (run["games"][1], "valid", False),
            (trace, "game_id", "../private"),
            (trace["history"][0], "illegal_action", True),
            (trace, "hidden_information_leak", True),
            (trace["decision_times_ms"][0], "zerg", float("nan")),
            (run, "games", run["games"][:-1]),
        ):
            with self.subTest(key=key):
                before = row.copy()
                row[key] = value
                with self.assertRaises(ValueError):
                    report(self.pairs, controller=self.source)
                row.clear()
                row.update(before)
        with self.assertRaises(ValueError):
            report(self.pairs * 2, controller=self.source)

    def test_opponent_aliases_match_only_when_effective_settings_agree(self):
        from handwritten_arena import identity
        control, trial = (run["record"]["frozen_conditions"] for run in self.source.runs.values())
        control["handwritten_evaluator"] = identity(dict(name="balanced", own=4, replies=4))
        alias = dict(name="other", own=4, replies=4, flags=dict(joint_edits=False))
        trial["handwritten_evaluator"] = identity(alias)
        result = report(self.pairs, self.source)
        self.assertEqual(list(result["opponent"]), ["balanced"])
        trial["handwritten_evaluator"] = identity(dict(alias, flags=dict(joint_edits=True)))
        with self.assertRaises(ValueError):
            report(self.pairs, self.source)

    def test_repeat_frequency_counts_distinct_matched_attempts_without_broadening_aliases(self):
        from handwritten_arena import identity
        control, trial = "exp-control-repeat", "exp-trial-repeat"
        for old, new in [(self.control, control), (self.trial, trial)]:
            run = deepcopy(self.source.runs[old])
            run["record"]["experiment_id"] = new
            run["record"]["frozen_conditions"]["handwritten_evaluator"] = identity(
                dict(name="renamed", specialist="retreat"))
            self.source.runs[new] = run
            for game in run["games"]:
                gid = game["game_id"]
                self.source.traces[new, gid] = self.source.traces[old, gid]
        self.source.runs[trial]["games"][1] = self.source.runs[control]["games"][1]
        self.source.traces[trial, self.worker] = self.source.traces[control, self.worker]
        pairs = self.pairs + [(control, trial)]
        data = report(pairs, self.source)
        self.assertEqual(len(data["new_losses"]), 5)
        self.assertEqual(list(data["opponent"]), ["retreat"])
        top = data["ranking"][0]
        self.assertEqual((top["frequency"], top["opponents"], top["former_wins"]), (3, 1, 3))
        self.assertEqual((top["verified_repeats"], top["repeat_attempts"]), (2, 3))
        self.assertAlmostEqual(top["reproduction_frequency"], 2/3)
        with self.assertRaises(ValueError):
            report(self.pairs + [(control, self.trial)], self.source)
        for exp in (control, trial):
            self.source.runs[exp]["games"][0]["start_sha256"] = "c"*64
        with self.assertRaises(ValueError):
            report(pairs, self.source)

    def test_separates_critical_review_findings_from_hypotheses(self):
        trace = self.source.traces[self.trial, self.worker]
        trace["decision_times_ms"][0]["zerg"] = 5001
        finding = dict(experiment_id=self.trial, game_id=self.worker, finding="critical_tactical_failure")
        result = report(self.pairs, self.source, findings=[finding])
        self.assertEqual(set(result["blocks"]), {"critical_tactical_failure", "turn_budget_exceeded"})
        self.assertEqual(result["new_losses"][1]["findings"], ["critical_tactical_failure"])
        self.assertEqual(result["measures"]["trial"]["captures_conceded"], 2)
        self.assertIsNone(result["measures"]["trial"]["retreat_orders"])
        self.assertEqual(result["measures"]["control"]["target_misses"], 0)
        for reason in ("hidden_information_leak", "illegal_action", "other"):
            with self.assertRaises(ValueError):
                report(self.pairs, self.source, findings=[dict(finding, finding=reason)])

    def test_exactly_five_points_is_a_tradeoff_and_caps_remain_separate(self):
        # Ten resolved seats, one win becomes a draw. One additional cap in both arms.
        for exp, run in self.source.runs.items():
            game = run["games"][0]
            trace = self.source.traces[exp, game["game_id"]]
            run["games"] = []
            for i in range(11):
                gid = f"mixed_force-s{8*i}-challenger-zerg"
                winner = "unresolved" if i == 10 else ("draw" if i == 0 and exp == self.trial else "challenger")
                run["games"].append(dict(game, game_id=gid, pair_id=gid.split("-challenger")[0],
                    scenario_seed=8*i, winner_agent=winner,
                    termination_reason="turn_limit" if i == 10 else "elimination"))
                self.source.traces[exp, gid] = dict(trace, game_id=gid, winner_agent=winner,
                                                   pair_id=gid.split("-challenger")[0])
        result = report(self.pairs, self.source)
        zerg = result["faction"]["zerg"]
        self.assertEqual(zerg["delta_pp"], -5)
        self.assertFalse(zerg["investigate"])
        self.assertEqual(zerg["trial"]["unresolved"], 1)
        self.assertAlmostEqual(zerg["trial"]["caps_as_losses"], 9.5/11)
        for run in self.source.runs.values():
            run["games"].pop(1)
        self.assertTrue(report(self.pairs, self.source)["family"]["mixed_force"]["investigate"])

    def test_ranks_recurrent_specialist_exposure_without_asserting_intent(self):
        result = report(self.pairs, self.source)
        top = result["ranking"][0]
        self.assertEqual(top["hypothesis"], "retreat_punishment")
        self.assertEqual(top["losses"], [1, 2, 3])
        self.assertEqual(top["families"], 3)
        self.assertEqual(top["distinct_openings"], 3)
        self.assertEqual(top["former_wins"], 3)
        self.assertEqual(result["ranking"][1]["hypothesis"], "command_defense")
        self.assertEqual(result["ranking"][1]["losses"], [2, 3])
        self.assertIsNone(result["measures"]["trial"]["opponent_response_coverage"])
        self.assertEqual(result["worst_matchups"], ["retreat/zerg"])

    def test_cli_does_not_print_private_path_or_partial_report_on_error(self):
        import subprocess
        result = subprocess.run([sys.executable, ROOT/"hex-strategy-game/tools/weakness_report.py",
                                 "/private/missing/sensitive", "trial"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(json.loads(result.stderr), {"error": "Invalid weakness evidence"})

    def test_rejects_unfair_play_and_incomparable_work_even_when_scores_look_valid(self):
        trial = self.source.runs[self.trial]
        trace = self.source.traces[self.trial, self.worker]
        policy = trial["record"]["frozen_conditions"]["challenger"]
        for row, key, value in [
            (trial["games"][0], "legal_play", False),
            (trace["history"][1], "fair_information", False),
            (policy, "configuration", json.dumps(dict(name="trial", own=6, replies=4))),
            (trial["games"][0], "material_latency_regression", True),
            (trace, "critical_tactical_failure", True),
        ]:
            with self.subTest(key=key):
                before = row.copy()
                row[key] = value
                if value is True:
                    self.assertIn(key, report(self.pairs, self.source)["blocks"])
                else:
                    with self.assertRaises(ValueError):
                        report(self.pairs, self.source)
                row.clear()
                row.update(before)

    def test_records_block_even_on_unchanged_result_and_reports_faction_measures(self):
        finding = dict(experiment_id=self.trial, game_id=self.worker, finding="material_latency_regression")
        run = self.source.runs[self.trial]
        run["games"][1] = self.source.runs[self.control]["games"][1]
        self.source.traces[self.trial, self.worker] = self.source.traces[self.control, self.worker]
        result = report(self.pairs, self.source, findings=[finding])
        self.assertEqual(result["blocking_findings"], [finding])
        self.assertEqual(result["faction"]["zerg"]["measures"]["trial"]["captures_completed"], 0)

    @unittest.skipUnless(os.getenv("T20_SCREEN"), "requires the original local T20 catalog")
    def test_frozen_t20_scorecard_and_all_first_divergences(self):
        root = Path(os.environ["T20_SCREEN"])
        pairs = [[root / f"exp-t20-{opponent}-{arm}" for arm in ("control", "selective")]
                 for opponent in ("predictive", "rush", "retreat", "balanced")]
        result = report(pairs)
        losses = result["new_losses"]
        self.assertEqual([g["first_difference"]["turn"] for g in losses], [1, 1, 1, 2, 4, 1, 2, 3, 2, 2, 3])
        self.assertEqual([g["opponent"] for g in losses if g["previous"] == "challenger"], ["retreat"]*3)
        self.assertEqual(result["overall"]["trial"]["caps_as_losses"], 28.5/64)
        self.assertEqual(result["ranking"][0]["hypothesis"], "command_defense")
        self.assertEqual(result["ranking"][0]["frequency"], 10)
        self.assertEqual({k for k, v in result["family"].items() if v["investigate"]},
                         {"worker_screen", "medic_hold", "baneling_flank"})
