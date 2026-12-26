import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
DOCS = ROOT / "docs/ai"
sys.path.insert(0, str(TOOLS))
import handwritten_arena as arena


def screen(root):
    plan = json.loads((DOCS / "t06-plan.json").read_text())
    manifest = json.loads((DOCS / "t06/exp-t06-handwritten/manifest.json").read_text())
    plan.update(experiment_id="exp-example", record_states=True)
    folder = root / plan["experiment_id"]
    folder.mkdir()
    (root / "records").mkdir()
    traces = []
    for game in manifest["games"]:
        history = []
        for i in range(game["turns_played"]):
            turn = dict(terran_actions=[], zerg_actions=[], state_before={"turn": i})
            for role in arena.ROLES:
                side = game[role + "_group"]
                turn[side + "_search_simulations"] = game[role + "_search"]["simulations"] if i == 0 else 0
            history.append(turn)
        traces.append(dict(game_id=game["game_id"], pair_id=game["pair_id"], history=history,
                           winner_agent=game["winner_agent"], decision_times_ms=[dict(terran=1, zerg=1)] * len(history)))
    record = arena.complete(arena.freeze(plan, manifest["code_revision"]), manifest, traces)
    (folder / "plan.json").write_text(json.dumps(plan))
    (folder / "manifest.json").write_text(json.dumps(manifest))
    (folder / "traces.jsonl").write_text("".join(json.dumps(t) + "\n" for t in traces))
    (root / "records/exp-example.json").write_text(json.dumps(record))
    return folder


class ResearchLeagueTest(unittest.TestCase):
    def test_screen_checks_start_states_even_when_totals_match(self):
        from research_evidence import load_screen
        with tempfile.TemporaryDirectory() as tmp:
            folder = screen(Path(tmp))
            record, manifest, traces = load_screen(folder)
            self.assertEqual(record["experiment_id"], "exp-example")
            self.assertEqual(manifest["games"][0]["winner_agent"], "draw")
            traces[0]["history"][0]["state_before"]["turn"] += 1
            (folder / "traces.jsonl").write_text("".join(json.dumps(t) + "\n" for t in traces))
            with self.assertRaisesRegex(ValueError, "Unmatched starts"):
                load_screen(folder)

    def test_unpinned_screens_require_recorded_starts_and_consistent_outcomes(self):
        from research_evidence import load_screen
        for change in ("empty", "null", "reason", "survivors", "capture"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                folder = screen(Path(tmp))
                path = folder / "traces.jsonl"
                traces = [json.loads(row) for row in path.read_text().splitlines()]
                if change in ("empty", "null"):
                    for trace in traces:
                        trace["history"][0]["state_before"] = {} if change == "empty" else None
                elif change == "reason":
                    traces[0]["termination_reason"] = "elimination"
                elif change == "capture":
                    traces[1]["history"][-1]["command_hex_capture_completed"] = dict(terran=False, zerg=True)
                else:
                    manifest = json.loads((folder / "manifest.json").read_text())
                    manifest["games"][1].update(termination_reason="elimination",
                                                final_alive_counts=dict(terran=0, zerg=1))
                    manifest["termination_counts"]["elimination"] = manifest["termination_counts"].pop("command_hex_capture")
                    (folder / "manifest.json").write_text(json.dumps(manifest))
                path.write_text("".join(json.dumps(t) + "\n" for t in traces))
                with self.assertRaises(ValueError):
                    load_screen(folder)

    def test_screen_rejects_recorded_conduct_violations(self):
        from research_evidence import load_screen
        for level, flag, value in [("game", "legal_play", False),
                                   ("trace", "hidden_information_leak", True),
                                   ("history", "illegal_action", True),
                                   ("history", "fair_information", False)]:
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as tmp:
                folder = screen(Path(tmp))
                path = folder / "traces.jsonl"
                traces = [json.loads(row) for row in path.read_text().splitlines()]
                manifest = json.loads((folder / "manifest.json").read_text())
                row = dict(game=manifest["games"][0], trace=traces[0], history=traces[0]["history"][0])[level]
                row[flag] = value
                (folder / "manifest.json").write_text(json.dumps(manifest))
                path.write_text("".join(json.dumps(t) + "\n" for t in traces))
                with self.assertRaisesRegex(ValueError, "conduct"):
                    load_screen(folder)

    def test_cli_reports_archived_draw_and_missing_opponents_without_ranking(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = screen(Path(tmp))
            roster = json.loads((DOCS / "research-league.json").read_text())
            roster["rules_version"] = json.loads((folder / "manifest.json").read_text())["rules_version"]
            path = folder.parent / "roster.json"
            path.write_text(json.dumps(roster))
            command = [sys.executable, TOOLS / "research_league.py", "--roster", path, "--screen", folder]
            data = json.loads(subprocess.check_output(command))
            row, = data["leaderboard"]
            self.assertEqual(row["opponents"]["balanced"]["match_score"], .25)
            self.assertIsNone(row["research_score"])
            self.assertIn("rush", row["missing_opponents"])
            self.assertIsNone(data["human_evidence"])
            self.assertIsNone(data["champion_qualification"])
            result = subprocess.run(command + ["--screen", folder], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("duplicate experiment", result.stderr)

    def test_duplicate_policy_cannot_hide_behind_a_new_name_or_disabled_flags(self):
        from research_league import leaderboard
        roster = json.loads((DOCS / "research-league.json").read_text())
        empty = leaderboard(roster, [])
        self.assertEqual(empty["original"]["revision"], "4550cd3e1121f97703af5c39ebc172fd3b029780")
        self.assertEqual(empty["leaderboard"], [])
        roster["opponents"]["historical"].append(dict(name="legacy", own=4, replies=4,
                                                      flags={"selective_depth": False}))
        with self.assertRaisesRegex(ValueError, "duplicate policy.*balanced.*legacy"):
            leaderboard(roster, [])

    def test_weighted_fixture_mirrors_repeats_and_caps(self):
        from research_league import leaderboard
        roster = json.loads((DOCS / "research-league.json").read_text())
        roster["families"] = ["mixed_force"]
        reports = []
        for category, group in roster["opponents"].items():
            for profile in group:
                outcomes = dict(champion="WW", strongest_research="LL", specialists="DD",
                                historical="WL", diverse="WW")[category]
                reports.append(self.report(roster, profile, outcomes, 8))
        data = leaderboard(roster, reports)
        row, = data["leaderboard"]
        self.assertAlmostEqual(row["research_score"], .6)
        self.assertAlmostEqual(row["elo_difference"], 70.44, places=2)
        self.assertIsNone(row["elo_interval95"])
        self.assertEqual(row["openings"], 1)
        self.assertEqual(row["categories"]["historical"]["factions"]["terran"]["match_score"], 1)
        self.assertEqual(row["categories"]["historical"]["families"]["mixed_force"]["match_score"], .5)
        champion = roster["opponents"]["champion"][0]
        reports.append(self.report(roster, champion, "LU", 16))
        reports.append(self.report(roster, champion, "LU", 16, suffix="repeat"))
        data = leaderboard(roster, reports)
        row, = data["leaderboard"]
        balanced = row["opponents"]["balanced"]
        self.assertEqual((balanced["games"], balanced["unresolved"], balanced["openings"]), (6, 2, 2))
        self.assertEqual(balanced["match_score"], .5)
        self.assertAlmostEqual(balanced["caps_as_losses"], 1/3)
        self.assertAlmostEqual(row["research_caps_as_losses"], .4)
        self.assertEqual(row["openings"], 2)
        self.assertEqual(row["elo_interval95"], [-800, 800])
        self.assertEqual(json.dumps(data, sort_keys=True), json.dumps(leaderboard(roster, reversed(reports)), sort_keys=True))

    def report(self, roster, opponent, scores, seed, suffix="", trial="trial"):
        revision = roster["rules_version"]
        frozen = dict(rules_version=revision, code_revision="git:" + revision,
                      handwritten_evaluator=arena.identity(opponent),
                      challenger=arena.identity(dict(name=trial, own=4, replies=4, flags={"joint_edits": trial == "trial"})))
        record = dict(experiment_id=f"exp-{opponent['name']}-{seed}-{trial}{suffix}", frozen_conditions=frozen,
                      status="completed")
        games = []
        for i, result in enumerate(scores):
            games.append(dict(scenario_seed=seed, base_scenario_id="mixed_force", challenger_group=("terran", "zerg")[i],
                              champion_group=("zerg", "terran")[i], max_turns=10, variation_seed=seed,
                              variation_passes=1, rotation_steps=0, command_hexes={}, hex_radius=4, start_sha256="f"*64,
                              winner_agent=dict(W="challenger", D="draw", L="champion", U="unresolved")[result]))
        return dict(record=record, games=games)

    def test_direct_comparison_uses_shared_openings_only_and_groups_repeats(self):
        from research_league import leaderboard
        roster = json.loads((DOCS / "research-league.json").read_text())
        champion = roster["opponents"]["champion"][0]
        reports = [self.report(roster, champion, "DL", 8, trial="control"),
                   self.report(roster, champion, "DL", 8, trial="control", suffix="repeat"),
                   self.report(roster, champion, "WW", 16, trial="control"),
                   self.report(roster, champion, "WU", 8)]
        comparison, = leaderboard(roster, reports)["comparisons"]
        self.assertEqual(comparison["openings"], 1)
        self.assertEqual(comparison["unmatched_pairs"], 1)
        self.assertEqual(comparison["opponents"]["balanced"]["caps_as_losses_delta"], .25)
        self.assertEqual(comparison["opponents"]["balanced"]["match_score_delta"], .5)
        self.assertTrue(comparison["equal_work_limits"])
        reports[-1]["games"][1]["start_sha256"] = "e"*64
        with self.assertRaisesRegex(ValueError, "Unmatched starts"):
            leaderboard(roster, reports)

    def test_opposite_resolved_seats_have_no_joint_score(self):
        from research_league import leaderboard
        roster = json.loads((DOCS / "research-league.json").read_text())
        opponent = roster["opponents"]["champion"][0]
        reports = [self.report(roster, opponent, "WU", 8, trial="control"),
                   self.report(roster, opponent, "UL", 8)]
        comparison, = leaderboard(roster, reports)["comparisons"]
        result = comparison["opponents"]["balanced"]
        self.assertIsNone(result["match_score_delta"])
        self.assertEqual(result["jointly_resolved_openings"], 0)
        self.assertEqual(result["unmatched_resolved_seats"], 2)
        self.assertEqual(result["caps_as_losses_delta"], -.5)

    def test_original_alias_only_matches_at_the_frozen_revision(self):
        from research_league import leaderboard
        roster = json.loads((DOCS / "research-league.json").read_text())
        data = leaderboard(roster, [])
        self.assertEqual(data["original"]["status"], "incompatible_rules")
        roster["rules_version"] = data["original"]["revision"]
        original = leaderboard(roster, [])["original"]
        self.assertEqual(original["alias_of"], "balanced")
        self.assertEqual(original["additional_weight"], 0)

    def test_data_pools_and_revisions_remain_separate(self):
        from research_league import leaderboard
        roster = json.loads((DOCS / "research-league.json").read_text())
        champion = roster["opponents"]["champion"][0]
        left = self.report(roster, champion, "WW", 8)
        right = self.report(roster, champion, "LL", 16)
        right["record"]["frozen_conditions"]["plan"] = {}
        with self.assertRaisesRegex(ValueError, "pool"):
            leaderboard(roster, [left, right])
        left["record"]["frozen_conditions"]["rules_version"] = "a"*40
        with self.assertRaisesRegex(ValueError, "incompatible"):
            leaderboard(roster, [left])

    def test_screen_rejects_unrecorded_policy_changes_and_unknown_sources(self):
        from research_evidence import load_screen
        with tempfile.TemporaryDirectory() as tmp:
            folder = screen(Path(tmp))
            path = folder / "manifest.json"
            manifest = json.loads(path.read_text())
            manifest["champion_settings"]["evaluator_settings"] = {"different": True}
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "settings"):
                load_screen(folder)
            record_path = folder.parent / "records/exp-example.json"
            record = json.loads(record_path.read_text())
            record["data_sources"][0]["source_id"] = "unregistered"
            record_path.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, "registered"):
                load_screen(folder)
