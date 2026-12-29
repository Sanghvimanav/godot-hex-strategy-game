"""Synthetic games and the public #158 record. No new measurements or private data."""
import json, os, subprocess, tempfile
import copy
import time
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))
import sentinel_screen as screen


class Screen(unittest.TestCase):
    def setUp(self):
        self.snapshot = screen.roster()
        self.starts = {str(seed): f"{seed:064x}" for seed in range(873000, 873008)}

    def historical_record(self):
        path = Path(__file__).resolve().parents[2] / "docs/ai/sentinel-158/records/exp-sentinel-screen-158.json"
        record = json.loads(path.read_text())
        screen.records.validate_record(record)
        return record

    def test_completed_screen_is_reserved_for_diagnosis_only(self):
        record = self.historical_record()
        screen.records.check_pools(record, {"datasets": []}, "diagnosis")
        for purpose in ("selection", "confirmation"):
            with self.assertRaises(ValueError):
                screen.records.check_pools(record, {"datasets": []}, purpose)
        with self.assertRaises(ValueError):
            screen.freeze("a" * 40, self.snapshot, self.starts, {"datasets": []})

    def test_exposed_games_cannot_be_relabelled_as_training_data(self):
        root = Path(__file__).resolve().parents[2] / "docs/ai/sentinel-158"
        manifest = json.loads((root / "evidence/exp-sentinel-screen-158.json").read_text())
        digest = manifest["digests_sha256"]["games.jsonl"]
        for seed, traces in [(873007, []), (9999999, [digest])]:
            dataset = dict(source_id="relabelled", pool="development", training=True,
                           seeds=[seed], trace_sha256=traces)
            with self.assertRaisesRegex(ValueError, "share an opening seed or trace"):
                screen.records.check_pools(self.historical_record(), {"datasets": [dataset]}, "diagnosis")

    def test_freeze_binds_both_seats_and_distinct_fresh_boards(self):
        with self.assertRaisesRegex(ValueError, "independent validation openings"):
            screen.freeze("a" * 40, self.snapshot, {**self.starts, "873000": self.starts["873007"]},
                          {"datasets": []})
        for side in ("terran", "zerg"):
            for field, value in [("root_simulations", 17), ("deadline_ms", 4999), ("refinement_ms", 0)]:
                changed = copy.deepcopy(self.snapshot)
                changed[side]["vanguard_sentinel"]["identity"][field] = value
                with self.assertRaisesRegex(ValueError, "effective roster changed"):
                    screen.freeze("a" * 40, changed, self.starts, {"datasets": []})

    @unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import for Arena inspection")
    def test_inspection_uses_arena_settings_without_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([os.environ["GODOT"], "--headless", "--log-file", tmp + "/inspect.log",
                                     "--path", str(Path(__file__).resolve().parents[2] / "hex-strategy-game"),
                                     "res://tools/sentinel_screen.tscn", "--", "inspect", "710013", "710014"],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(next(line for line in result.stdout.splitlines() if line.startswith("{")))
            self.assertEqual(data["roster"], self.snapshot)
            self.assertEqual(set(data["openings"]), {"710013", "710014"})
            self.assertNotEqual(data["openings"]["710013"], data["openings"]["710014"])
            self.assertEqual(len(data["fixtures"]), 32)
            self.assertIn([710013, "predictive", "zerg", "vanguard_sentinel"], data["fixtures"])
            self.assertIn([710014, "balanced", "terran", "balanced"], data["fixtures"])

    def games(self):
        for seed in range(873000, 873008):
            for name in ("balanced", "predictive", "rush", "retreat"):
                for side in ("terran", "zerg"):
                    for arm in ("balanced", "vanguard_sentinel"):
                        decisions = {}
                        for team in ("terran", "zerg"):
                            profile = arm if team == side else name
                            root = 16 if profile in screen.ARMS else 0
                            depth = 8 if profile == "vanguard_sentinel" else 0
                            decisions[team] = dict(profile=profile, root=root, refinement=depth,
                                                   total=root + depth, us=1000, orders=[dict(unit_id=7, path=[[depth, 1]])],
                                                   completed_rows=2 if depth else 0,
                                                   stage=2 if depth else 1, poll=0, stop="complete" if depth else "", feedback=[])
                        yield dict(fixture=[seed, name, side, arm], initial=self.starts[str(seed)],
                                   family=screen.FAMILIES[seed % 8], turns=[decisions],
                                   outcome="loss" if arm == "balanced" else "win",
                                   verdict=dict(status="terminal", draw=False, winner=side if arm != "balanced"
                                                else ("terran" if side == "zerg" else "zerg")),
                                   replay=dict(board=True, original=True, legal=True))

    def test_matched_screen_groups_all_opponents_and_seats_per_start(self):
        report = screen.report(self.starts, list(self.games()))
        self.assertEqual(report["overall"]["groups"], 8)
        self.assertEqual(report["overall"]["delta"], 1)
        self.assertAlmostEqual(report["overall"]["interval95"][0], 0.03968, places=3)
        self.assertEqual(report["overall"]["changed_orders"], 64)
        self.assertEqual(report["families"]["mixed_force"]["groups"], 1)
        self.assertEqual(report["factions"]["zerg"]["trial"]["score"], 1)
        self.assertEqual(report["opponents"]["balanced"]["control"]["caps_as_losses"], 0)
        self.assertEqual(report["work"]["vanguard_sentinel"]["refinement"], 512)
        self.assertEqual(report["work"]["vanguard_sentinel"]["p95_ms"], 1)
        self.assertFalse(report["sealed_dispatch"])

    def test_rejects_substitution_replay_gaps_and_misreported_work(self):
        games = list(self.games())
        for change in [
            lambda g: g.pop(), lambda g: g.append(g[0]),
            lambda g: g[0].update(initial="0"*64), lambda g: g[0]["fixture"].__setitem__(0, 710013),
            lambda g: g[0]["replay"].update(original=False), lambda g: g[1]["replay"].update(board=False),
            lambda g: g[1]["turns"][0]["terran"].update(root=17, total=25),
            lambda g: g[1]["turns"][0]["terran"].update(total=16),
            lambda g: g[3]["turns"][0]["zerg"].update(profile="balanced"),
            lambda g: g[3]["turns"][0]["zerg"].update(us=5000001),
            lambda g: g[0].update(outcome="unresolved"),
            lambda g: g[1]["turns"][0]["terran"].update(stage=1),
            lambda g: g[1]["verdict"].update(winner="zerg")
        ]:
            sample = copy.deepcopy(games)
            change(sample)
            with self.assertRaises(ValueError):
                screen.report(self.starts, sample)

    @unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import for one-turn check")
    def test_one_turn_both_seats_reproduce_board_and_original_decisions_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([os.environ["GODOT"], "--headless", "--log-file", tmp + "/sample.log",
                                     "--path", str(Path(__file__).resolve().parents[2] / "hex-strategy-game"),
                                     "res://tools/sentinel_screen.tscn", "--", "sample"],
                                    capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("SCRIPT ERROR", result.stderr)
            data = json.loads(next(line for line in result.stdout.splitlines() if line.startswith("{")))
            for side in ("terran", "zerg"):
                self.assertTrue(data[side]["board"])
                self.assertTrue(data[side]["legal"])
                self.assertTrue(data[side]["original"])
                self.assertEqual(data[side]["cutoff"], {"poll": 1, "stage": 1, "refinement": 0, "original": True})

    def test_freshness_includes_exposed_boards_and_run_needs_reviewed_freeze(self):
        probe = dict(roster=self.snapshot, openings={**self.starts, "710013": "a" * 64})
        record = self.historical_record()
        with self.assertRaises(ValueError):
            screen.admit(record, "a" * 40, probe, [710013])
        probe["openings"]["710013"] = self.starts["873000"]
        with self.assertRaisesRegex(ValueError, "exposed opening"):
            screen.prepare("a" * 40, probe, [710013])

    def test_caps_and_family_regression_block_automatic_progression(self):
        games = list(self.games())
        for g in games:
            if g["family"] == "mixed_force":
                if g["fixture"][-1] == "balanced":
                    g["outcome"] = "draw"
                    g["verdict"].update(draw=True, winner="")
                else:
                    g["outcome"] = "unresolved"
                    g["verdict"].update(status="turn_limit", winner="")
                    g["turns"] *= 10
        report = screen.report(self.starts, games)
        self.assertEqual(report["families"]["mixed_force"]["trial"]["score"], None)
        self.assertEqual(report["families"]["mixed_force"]["delta"], -.5)
        self.assertIn("mixed_force", report["investigate"])
        self.assertEqual(report["overall"]["trial"]["score"], 1)
        self.assertEqual(report["overall"]["trial"]["caps_as_losses"], .875)
        self.assertFalse(report["sealed_dispatch"])

    def test_timeout_reports_only_complete_groups_and_never_qualifies(self):
        partial = screen.partial(self.starts, list(self.games())[:19])
        self.assertEqual(partial["completed_games"], 19)
        self.assertEqual(partial["complete_groups"], 1)
        self.assertFalse(partial["sealed_dispatch"])
        self.assertEqual(partial["overall"]["changed_orders"], 8)

    def synthetic_plan(self):
        # Build a pre-measurement fixture without re-admitting the exposed sample.
        record = self.historical_record()
        record["frozen_conditions"]["plan"]["openings"] = self.starts
        record.update(status="planned", measurements=[], raw_evidence=[], evidence_quality="not_yet_measured",
                      pipeline=dict(started_at=record["created_at"], cycles=[], training_source_ids=[]),
                      promotion_gate=dict(gate_version="validation-only-v1", state="not_assessed",
                                          snapshot={"purpose": "selection"}))
        return record

    def test_record_completed_once_with_validation_only_evidence(self):
        record = self.synthetic_plan()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            screen.records.start_experiment(root, record)
            screen.finish(root, record, list(self.games()), lambda: 25)
            completed = json.loads((root / "records/exp-sentinel-screen-158.json").read_text())
            self.assertEqual(completed["status"], "completed")
            self.assertFalse(completed["promotion_gate"]["eligibility_assessment"]["eligible"])

    @unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import for fixture checks")
    def test_worker_accepts_pinned_plan_only_and_cli_requires_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "games.jsonl"
            args = [sys.executable, "-B", str(Path(screen.__file__)), "run", tmp,
                    "--excluded", str(root / "missing")]
            denied = subprocess.run(args, capture_output=True, text=True)
            self.assertIn("requires --authorized", denied.stderr)
            self.assertFalse(out.exists())
            settings = self.snapshot
            settings["zerg"]["vanguard_sentinel"]["settings"]["hidden_memory"] = False
            (root / "plan.json").write_text(json.dumps(dict(roster=settings, seeds=list(range(873000,873008)),
                                                            openings=self.starts)))
            check = subprocess.run([os.environ["GODOT"], "--headless", "--log-file", tmp + "/dry.log",
                                    "--path", str(screen.handwritten_arena.PROJECT),
                                    "res://tools/sentinel_screen.tscn", "--", "check", tmp],
                                   capture_output=True, text=True, timeout=20)
            self.assertEqual(check.returncode, 1)
            self.assertIn("roster or openings", check.stderr)
            self.assertFalse(out.exists())

    def test_runner_requires_remaining_daily_headroom_and_power(self):
        from research_resources import Conditions
        for seconds, games, battery, space in [(3599, 128, False, True), (3600, 127, False, True),
                                                (3600, 128, True, True), (3600, 128, False, False)]:
            with self.assertRaises(ValueError):
                screen.capacity(seconds, games, Conditions(True, battery, False, space))

    def test_resolved_decline_triggers_review_even_when_cap_score_improves(self):
        games = list(self.games())
        for g in games:
            if g["family"] != "mixed_force":
                continue
            seed, opponent, side, arm = g["fixture"]
            if arm != "balanced":
                g.update(outcome="draw")
                g["verdict"].update(draw=True, winner="")
            elif opponent == "rush":
                g.update(outcome="win")
                g["verdict"].update(winner=side)
            else:
                g.update(outcome="unresolved")
                g["verdict"].update(status="turn_limit", winner="")
                g["turns"] *= 10
        result = screen.report(self.starts, games)
        self.assertEqual(result["families"]["mixed_force"]["delta"], .25)
        self.assertIn("mixed_force", result["investigate"])

    def test_cutoff_before_any_completed_row_delivers_root_only(self):
        games = list(self.games())
        for index, side in [(1, "terran"), (3, "zerg")]:
            games[index]["turns"][0][side].update(stage=1, completed_rows=0, poll=4, stop="deadline")
        result = screen.report(self.starts, games)
        self.assertEqual(result["work"]["vanguard_sentinel"]["root_only"], 2)
        games[1]["turns"][0]["terran"]["stage"] = 2
        with self.assertRaises(ValueError):
            screen.report(self.starts, games)

    def test_failed_launch_consumes_shared_attempt_across_output_folders(self):
        from datetime import datetime, timezone
        from research_resources import Admission, Conditions
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "shared"
            def worker():
                return Admission(ledger, probe=lambda: Conditions(True, False, False, True),
                                 clock=lambda: datetime(2026, 1, 1, 18, tzinfo=timezone.utc))
            first = Path(tmp) / "first"
            first.mkdir()
            with self.assertRaisesRegex(ValueError, "interrupted"):
                with screen.attempt(worker(), first, time.monotonic()) as poll:
                    self.assertEqual(worker().report()["games"]["reserved"], 128)
                    (first / "launches").write_bytes(b"xx")
                    poll()
                    with self.assertRaisesRegex(ValueError, "active_use|duplicate_attempt"):
                        with screen.attempt(worker(), Path(tmp) / "second", time.monotonic()):
                            self.fail("concurrent run")
                    raise ValueError("interrupted")
            self.assertEqual(worker().report()["games"]["used"], 2)
            self.assertEqual(worker().report()["games"]["reserved"], 0)
            with self.assertRaisesRegex(ValueError, "duplicate_attempt"):
                with screen.attempt(worker(), Path(tmp) / "third", time.monotonic()):
                    self.fail("retry")

    def test_expired_verification_cannot_publish_a_completed_screen(self):
        record = self.synthetic_plan()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            screen.records.start_experiment(root, record)
            with self.assertRaises(TimeoutError):
                screen.finish(root, record, list(self.games()), lambda: 3600.1)
            self.assertFalse((root / "report.json").exists())
