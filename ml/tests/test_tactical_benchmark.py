"""Synthetic public Arena evidence. No planning, worker launches or sealed inputs."""
from contextlib import redirect_stderr
from datetime import datetime, timezone
import hashlib
import io
import json
import tempfile
from pathlib import Path
import signal
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game" / "tools"))
import economy_transfer
import experiment_records
from research_resources import Admission, Conditions
from sentinel_screen import roster
import tactical_benchmark


REVISION = "a" * 40


def fixtures():
    pairs = []
    for seed, family in enumerate(("contact", "column", "pincer", "echelon", "screen", "reserve"), 1):
        initial = dict(formation=family, command_hexes=dict(terran=[3, 0], zerg=[-3, 0]))
        turn = dict(state_before=initial, terran_actions=[], zerg_actions=[],
                    terran_search_simulations=16, zerg_search_simulations=16,
                    decision_times_ms=dict(terran=25, zerg=100),
                    alive_after=dict(terran=3, zerg=2),
                    command_hex_capture_completed=dict(terran=True, zerg=False))
        games = [dict(challenger_group=side, champion_group=other, history=[turn],
                      winner_group="terran", status="terminal", termination_reason="command_hex_capture")
                 for side, other in (("terran", "zerg"), ("zerg", "terran"))]
        suite = dict(benchmark="public_tactical_command", arena_suite_version=1, map_profile="tactical_six_v1")
        pair = dict(suite=suite, seed=seed, family=family, cap=60, initial=initial,
                    games=games, roster=roster()["terran"])
        pairs.append(economy_transfer._evidence(pair, REVISION))
    return pairs


class TacticalBenchmarkTest(unittest.TestCase):
    def test_sentinel_results_follow_the_mirrored_seat(self):
        report = tactical_benchmark.report(fixtures(), REVISION)
        self.assertEqual(report["overall"], dict(win=6, loss=6, draw=0, turn_cap=0))
        self.assertEqual(report["factions"]["terran"]["win"], 6)
        self.assertEqual(report["factions"]["zerg"]["loss"], 6)
        self.assertEqual(report["formations"]["reserve"], dict(win=1, loss=1, draw=0, turn_cap=0))
        self.assertEqual(report["timing"]["vanguard_sentinel"]["p95_ms"], 100)
        self.assertEqual(report["promotion_gate"], "diagnostic_only")

    def test_incomplete_or_duplicated_mirrors_are_rejected(self):
        for side in (0, 1):
            pairs = fixtures()
            manifest, traces = pairs[0]
            manifest["games"][side] = manifest["games"][1 - side]
            traces[side] = traces[1 - side]
            with self.assertRaises(ValueError):
                tactical_benchmark.report(pairs, REVISION)
        for pairs in (fixtures()[:-1], fixtures() + fixtures()[:1]):
            with self.assertRaises(ValueError):
                tactical_benchmark.report(pairs, REVISION)

    def test_wrong_formation_or_short_cap_in_either_seat_is_rejected(self):
        for side in (0, 1):
            for change in (dict(base_scenario_id="reserve"), dict(max_turns=1)):
                pairs = fixtures()
                for game in pairs[0][0]["games"][side:]:
                    game.update(change)
                with self.assertRaises(ValueError):
                    tactical_benchmark.report(pairs, REVISION)

    def test_cli_requires_explicit_authorization_and_output_outside_checkout(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            tactical_benchmark.main(["--artifact-dir", "/tmp"])
        with self.assertRaisesRegex(ValueError, "outside"):
            tactical_benchmark.main(["--artifact-dir", str(Path(__file__).parent), "--authorize-local-run"])

    def test_supervised_public_run_accounts_for_both_seats_and_replays_without_planning(self):
        pairs = fixtures()

        dispatched = []

        class Synthetic:
            def play_pair(self, folder, godot, revision, seed, seconds, log):
                record, = (folder.parent / "records").glob("*.json")
                dispatched.append(experiment_records.validate_record(json.loads(record.read_text())))
                (folder / "play.json").write_text(json.dumps(pairs[seed - 1]))
                return pairs[seed - 1]

            def replay_saved(self, folder, godot, revision, seconds, log):
                return json.loads((folder / "play.json").read_text())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "result"
            ledger = Path(tmp) / "ledger"
            ledger.mkdir()
            admission = Admission(ledger, probe=lambda: Conditions(True, False, False, True),
                                  clock=lambda: datetime(2026, 12, 1, 18, tzinfo=timezone.utc))
            suite = Synthetic()
            tactical_benchmark.run(root, "unused", suite, admission, lambda: REVISION)
            suite.play_pair = lambda *args: self.fail("replay attempted to plan")
            tactical_benchmark.verify(root, "unused", suite, lambda: REVISION)
            self.assertEqual(admission.report()["games"]["used"], 12)
            path = root / "report.json"
            saved = json.loads(path.read_text())
            experiment = saved["attempt"].split(":")[0]
            self.assertEqual([r["status"] for r in dispatched], ["in_progress"] * 6)
            record = experiment_records.validate_record(json.loads((root / "records" / f"{experiment}.json").read_text()))
            self.assertEqual(record["status"], "completed")
            self.assertEqual(record["promotion_gate"]["state"], "diagnostic_only")
            conditions = record["frozen_conditions"]
            self.assertEqual(conditions, dispatched[0]["frozen_conditions"])
            self.assertEqual(conditions["fixture_or_seed_source"], "tactical_six_v1")
            self.assertEqual(conditions["plan"]["suite"], saved["suite"])
            self.assertEqual(record["measurements"][0]["raw_metrics"], saved)
            evidence = json.loads((root / "evidence" / f"{experiment}.json").read_text())
            self.assertEqual(evidence["normalized_metrics"], saved)
            self.assertEqual(evidence["frozen_provenance"], conditions)
            for family in saved["formations"]:
                raw = f"{family}/play.json"
                self.assertEqual(evidence["digests_sha256"][raw], hashlib.sha256((root / raw).read_bytes()).hexdigest())
            saved["overall"]["win"] = 12
            path.write_text(json.dumps(saved))
            with self.assertRaises(ValueError):
                tactical_benchmark.verify(root, "unused", suite, lambda: REVISION)

    def test_final_revision_timeout_invalidates_the_attempt_and_settles_both_seats(self):
        pairs = fixtures()

        class Synthetic:
            def play_pair(self, folder, godot, revision, seed, seconds, log):
                return pairs[seed - 1]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "result"
            ledger = Path(tmp) / "ledger"
            ledger.mkdir()
            admission = Admission(ledger, probe=lambda: Conditions(True, False, False, True),
                                  clock=lambda: datetime(2026, 12, 1, 18, tzinfo=timezone.utc))

            def revision():
                if (root / "reserve").exists():
                    if signal.getitimer(signal.ITIMER_REAL)[0] > 0:
                        signal.raise_signal(signal.SIGALRM)
                    self.fail("final revision check had no active deadline")
                return REVISION

            with self.assertRaises(TimeoutError):
                tactical_benchmark.run(root, "unused", Synthetic(), admission, revision)
            path, = (root / "records").glob("*.json")
            self.assertEqual(json.loads(path.read_text())["status"], "invalidated")
            self.assertEqual(admission.report()["games"]["used"], 12)
            self.assertFalse((root / "report.json").exists())

    def test_invalid_timing_or_incorrect_winner_rejected_in_both_seats(self):
        for side in (0, 1):
            pairs = fixtures()
            pairs[0][1][side]["decision_times_ms"][0] = dict(terran=25, zerg=-1)
            with self.assertRaises(ValueError):
                tactical_benchmark.report(pairs, REVISION)
            pairs = fixtures()
            pairs[0][0]["games"][side]["winner_group"] = "zerg"
            with self.assertRaises(ValueError):
                tactical_benchmark.report(pairs, REVISION)
