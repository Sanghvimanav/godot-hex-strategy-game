"""One synthetic turn per faction. No validation dispatch."""
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))


@unittest.skipUnless(os.getenv("GODOT"), "set GODOT after import")
class ComparisonTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.root / "pair"
        self.godot = os.environ["GODOT"]
        path = self.root / "synthetic.json"
        path.write_text(json.dumps(dict(format="tactical_orders_v1", weights=[0.0]*19,
            source_id="fixture", datasets={"fixture": {}}, plan_sha256="f"*64,
            epoch=1, rows=4, parent=None, ancestry=[])))
        self.checkpoint = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def _allocation(self):
        from ml.tests.test_tactical_reservations import start, disguise
        return dict(pool="selection",
                    pools=dict(training=[start(10201)], development=[start(20011)],
                               diagnostic=[start(20012)], selection=[disguise(start(20013))], v22=[start(20014)]),
                    history=dict(rehearsal=[], calibration=[], comparison=[], reserved=[], practice=[]))

    def test_new_comparisons_require_practice_ancestry_and_exclude_every_snapshot(self):
        from ml.tests.test_tactical_reservations import start
        from phase1_demos import family
        import proposal_comparison as comparison

        allocation = self._allocation()
        history = allocation["history"]
        del history["practice"]
        with self.assertRaisesRegex(ValueError, "practice"):
            comparison.preflight(self.godot, [20013], 30, self.checkpoint, **allocation)
        prior = dict(sources={"first": 1701}, families=[family(start(20015))])
        for seed, geometry in [(1702, 20013), (20014, 20016)]:
            history["practice"] = [prior, dict(sources={"second": seed}, families=[family(start(geometry))])]
            with self.assertRaisesRegex(ValueError, "practice"):
                comparison.preflight(self.godot, [20013], 30, self.checkpoint, **allocation)
        history["practice"] = [prior]
        plan = comparison.preflight(self.godot, [20013], 30, self.checkpoint, **allocation)
        history["practice"].clear()
        with self.assertRaisesRegex(ValueError, "reservation changed"):
            comparison.run_pair(plan, 20013, self.folder, self.godot, 5, authorized=True, **allocation)
        self.assertFalse(self.folder.exists())

    def test_only_reserved_fresh_geometries_can_reach_comparison_dispatch(self):
        from ml.tests.test_tactical_reservations import start, disguise
        import proposal_comparison as comparison
        allocation = self._allocation()
        for seed in (20301, 20302, 20303, 20304, 20307, 20308, 20011, 20014):
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                comparison.preflight(self.godot, [seed], 30, self.checkpoint, **allocation)
        with self.assertRaises(ValueError):
            comparison.preflight(self.godot, [20013], 30, self.checkpoint)
        with self.assertRaises(ValueError):
            comparison.preflight(self.godot, [20014], 30, self.checkpoint, **dict(allocation, pool="v22"))

        plan = comparison.preflight(self.godot, [20013], 30, self.checkpoint, **allocation)
        self.assertNotIn("pools", plan)
        self.assertNotIn("history", plan)
        for seed in (20013, 20015):
            allocation["history"]["reserved"] = [disguise(start(seed))]
            with self.assertRaises(ValueError):
                comparison.run_pair(plan, 20013, self.folder, self.godot, 5, authorized=True, **allocation)
            self.assertFalse(self.folder.exists())

    def _move_model(self):
        path = Path(self.checkpoint["path"])
        model = json.loads(path.read_bytes())
        model.pop("weights")
        model.update(format="synthetic_move_v1", move_bonus=2, input_schema="proposal_inputs_v1")
        path.write_text(json.dumps(model))
        return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    format=model["format"], input_schema=model["input_schema"])

    def test_synthetic_scorer_preserves_linear_movement_orders_and_search_work(self):
        from tactical_six import initial_from_cells
        path = Path(self.checkpoint["path"])
        model = json.loads(path.read_bytes())
        model["weights"][0] = 2
        path.write_text(json.dumps(model))
        source = self.root / "opening.json"
        source.write_text(json.dumps(dict(initial=initial_from_cells([(1, 0), (3, 0), (5, 0)]))))
        project = Path(__file__).resolve().parents[2] / "hex-strategy-game"

        def play(name):
            result = self.root / (name + ".json")
            subprocess.run([self.godot, "--headless", "--log-file", self.root / "fixture.log",
                            "--path", project, "res://tests/proposal_arena.tscn", "--", source, result,
                            path, hashlib.sha256(path.read_bytes()).hexdigest()], check=True, timeout=30)
            return json.loads(result.read_bytes())

        control = play("linear")
        retained = self._move_model()
        synthetic = play("move")
        for side in ["terran", "zerg"]:
            proposal = synthetic[side]["proposal"]
            self.assertEqual(proposal["score"], 6)
            for key in ("sha256", "format", "input_schema"):
                self.assertEqual(proposal[key], retained[key])
            self.assertEqual(control[side]["proposal"]["format"], "tactical_orders_v1")
            for key in ("actions", "legal_count", "replaced"):
                self.assertEqual(proposal[key], control[side]["proposal"][key])
            for key in ("submitted", "candidates", "simulations"):
                self.assertEqual(synthetic[side][key], control[side][key])

    def test_comparison_rejects_stale_missing_and_incompatible_models_before_play(self):
        import proposal_comparison as comparison
        checkpoint = self._move_model()
        path = Path(checkpoint["path"])
        for invalid in (self.checkpoint, dict(checkpoint, path=str(self.root / "missing")),
                        dict(checkpoint, format="tactical_orders_v1"),
                        dict(checkpoint, input_schema="unknown")):
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                comparison.preflight(self.godot, [20013], 30, invalid, **self._allocation())
        model = json.loads(path.read_bytes())
        for change in (dict(input_schema="unknown"), dict(format="unknown"), dict(move_bonus="2")):
            path.write_text(json.dumps(dict(model, **change)))
            descriptor = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                comparison.preflight(self.godot, [20013], 30, descriptor, **self._allocation())

    def test_replay_binds_effective_format_and_schema_from_minimal_descriptor(self):
        import proposal_comparison as comparison
        retained = self._move_model()
        request = {key: retained[key] for key in ("path", "sha256")}
        plan, attempt = comparison.rehearse(self.folder, self.godot, request)
        self.assertEqual(plan["checkpoint"], retained)
        path = self.folder / "rehearse.json"
        pair = json.loads(path.read_bytes())
        for game in pair["games"]:
            turn, = game["history"]
            settings = turn["work"][game["challenger_group"]]["effective_settings"]
            self.assertEqual(settings["proposal_checkpoint"], retained)
            self.assertNotIn("proposal_checkpoint", turn["work"][game["champion_group"]]["effective_settings"])
            self.assertEqual(turn["learned"]["format"], "synthetic_move_v1")
            self.assertEqual(turn["learned"]["input_schema"], "proposal_inputs_v1")
        self.assertEqual(comparison.verify_pair(plan, self.folder, self.godot, 30), attempt)
        pair["games"][0]["history"][0]["learned"]["format"] = "tactical_orders_v1"
        path.write_text(json.dumps(pair))
        receipt = self.folder / "attempt.json"
        forged = json.loads(receipt.read_bytes())
        forged["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(forged))
        with self.assertRaisesRegex(ValueError, "recheck"):
            comparison.verify_pair(plan, self.folder, self.godot, 30)

    def test_same_observation_control_and_live_orders_replay_for_both_factions(self):
        import proposal_comparison as comparison
        plan, attempt = comparison.rehearse(self.folder, self.godot, self.checkpoint)
        pair = json.loads((self.folder / "rehearse.json").read_bytes())
        for game, side in zip(pair["games"], ["terran", "zerg"], strict=True):
            self.assertEqual(game["challenger_group"], side)
            turn, = game["history"]
            self.assertEqual(turn["learned"]["sha256"], self.checkpoint["sha256"])
            self.assertIn(turn["learned"]["actions"], [p["actions"] for p in turn["proposals"][side]["plans"]])
            self.assertIn(turn["control"]["actions"], turn["control"]["candidates"])
            for faction, work in turn["work"].items():
                self.assertEqual(work["effective_settings"].get("proposal_checkpoint"),
                                 dict(self.checkpoint, format="tactical_orders_v1", input_schema="proposal_inputs_v1")
                                 if faction == side else None)
                self.assertLessEqual(turn["decision_times_ms"][faction], 5000)
        self.assertEqual(comparison.verify_pair(plan, self.folder, self.godot, 30), attempt)

    def test_no_dispatch_without_admission_time_and_fresh_validation_openings(self):
        import proposal_comparison as comparison
        with self.assertRaises(PermissionError):
            comparison.run_pair({}, 20301, self.folder, self.godot, 5)
        for seeds in ([20001], [20201], [10001], [20301, 20301]):
            with self.assertRaises(ValueError):
                comparison.preflight(self.godot, seeds, 30, self.checkpoint)
        with self.assertRaises(ValueError):
            comparison.run_pair(dict(seconds_cap=30, seeds=[20301]), 20301,
                                self.folder, self.godot, 0, authorized=True)
        self.assertFalse(self.folder.exists())

    def test_receipt_reports_decisions_and_caps_but_rejects_changed_orders(self):
        import proposal_comparison as comparison
        plan, _ = comparison.rehearse(self.folder, self.godot, self.checkpoint)
        report = comparison.report(plan, [self.folder])
        self.assertEqual(report["learned"]["overall"]["caps"], 2)
        self.assertEqual(report["paired_decisions"], 2)
        self.assertEqual(report["timing"]["control"]["decisions"], 2)
        self.assertEqual(report["timing"]["matched_control"]["decisions"], 2)
        self.assertGreater(report["timing"]["matched_control"]["total_ms"], 0)
        self.assertEqual(report["verdict"], "inconclusive")
        path = self.folder / "rehearse.json"
        pair = json.loads(path.read_bytes())
        pair["games"][0]["history"][0]["control"]["actions"] = []
        path.write_text(json.dumps(pair))
        with self.assertRaisesRegex(ValueError, "changed"):
            comparison.report(plan, [self.folder])
        receipt = self.folder / "attempt.json"
        forged = json.loads(receipt.read_bytes())
        forged["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        receipt.write_text(json.dumps(forged))
        with self.assertRaisesRegex(ValueError, "recheck"):
            comparison.verify_pair(plan, self.folder, self.godot, 30)

    def test_identical_team_in_reverse_order_does_not_displace_an_alternative(self):
        from tactical_six import initial_from_cells
        path = Path(self.checkpoint["path"])
        model = json.loads(path.read_bytes())
        model["weights"][10] = 1.0  # advance straight toward the opposing Command
        path.write_text(json.dumps(model))
        source = self.root / "opening.json"
        source.write_text(json.dumps(dict(initial=initial_from_cells([(1, 0), (3, 0), (5, 0)]))))
        result = self.root / "orders.json"
        project = Path(__file__).resolve().parents[2] / "hex-strategy-game"
        subprocess.run([self.godot, "--headless", "--log-file", self.root / "fixture.log",
                        "--path", project, "res://tests/proposal_arena.tscn", "--", source, result,
                        path, hashlib.sha256(path.read_bytes()).hexdigest(), "reverse"], check=True, timeout=30)
        seat = json.loads(result.read_bytes())["terran"]
        orders = seat["proposal"]["actions"]
        self.assertIn(list(reversed(orders)), seat["candidates"])
        self.assertFalse(seat["proposal"]["replaced"])

    def test_two_models_swap_factions_under_identical_search_limits(self):
        import proposal_comparison as comparison
        path = self.root / "control.json"
        path.write_bytes(Path(self.checkpoint["path"]).read_bytes())
        control = dict(self.checkpoint, path=str(path))
        candidate = self._move_model()
        plan, attempt = comparison.rehearse(self.folder, self.godot, candidate, control=control)
        self.assertFalse(attempt["failure"])
        pair = json.loads((self.folder / "rehearse.json").read_bytes())
        for game, side in zip(pair["games"], ["terran", "zerg"], strict=True):
            turn, = game["history"]
            limits = []
            for actor in ("terran", "zerg"):
                settings = turn["work"][actor]["effective_settings"].copy()
                expected = (candidate if actor == side else control)["sha256"]
                self.assertEqual(settings.pop("proposal_checkpoint")["sha256"], expected)
                self.assertEqual(turn["models"][actor]["sha256"], expected)
                limits.append(settings)
            self.assertEqual(*limits)
        self.assertEqual(comparison.verify_pair(plan, self.folder, self.godot, 30), attempt)
        report = comparison.report(plan, [self.folder])
        self.assertEqual(report["games"], 2)
        self.assertNotIn("matched_control", report["timing"])
        for row in [report, *report["by_game"]]:
            for key in ("paired_decisions", "candidate_changes", "order_changes", "first_change"):
                self.assertNotIn(key, row)
        for seat in ("learned", "control"):
            overall = report[seat]["overall"]
            self.assertNotIn("score", overall)
            self.assertIsNone(overall["resolved_only_score"])
            self.assertEqual(overall["caps"], 2)

    def _value(self):
        path = self.root / "value.json"
        path.write_text(json.dumps(dict(format="tactical_position_value_v1",
            weights=[i/10 for i in range(12)], train_sha256="a"*64)))
        return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def test_fixed_control_ablation_swaps_both_policies_and_replays(self):
        import proposal_comparison as comparison
        path = self.root / "control.json"
        path.write_bytes(Path(self.checkpoint["path"]).read_bytes())
        control = dict(self.checkpoint, path=str(path))
        candidate = self._move_model()
        value = self._value()
        for arm, model in [("A", None), ("B", value)]:
            folder = self.root / arm
            plan, attempt = comparison.rehearse(folder, self.godot, candidate,
                                                ablation=arm, control=control, value=model)
            self.assertEqual(plan["ablation"], arm)
            self.assertFalse(attempt["failure"])
            self.assertEqual(comparison.verify_pair(plan, folder, self.godot, 30), attempt)
            pair = json.loads((folder / "rehearse.json").read_bytes())
            for game in pair["games"]:
                turn, = game["history"]
                self.assertEqual("value" in turn, arm == "B")
                settings = []
                for team in ("challenger_group", "champion_group"):
                    work = turn["work"][game[team]]
                    self.assertEqual(work["completed_stage"], 2)
                    opts = work["effective_settings"].copy()
                    policy = candidate if team == "challenger_group" else control
                    self.assertEqual(opts.pop("proposal_checkpoint")["sha256"], policy["sha256"])
                    self.assertEqual(opts.pop("value_checkpoint", None), model if policy == candidate else None)
                    settings.append(opts)
                self.assertEqual(*settings)
            report = comparison.report(plan, [folder])
            self.assertEqual(report["paired"]["primary"]["mean"], .5)
            self.assertEqual(report["control_sha256"], control["sha256"])

    def test_fixed_control_requires_explicit_matching_arm_and_distinct_policies(self):
        import proposal_comparison as comparison
        value = self._value()
        path = self.root / "control.json"
        path.write_bytes(Path(self.checkpoint["path"]).read_bytes())
        control = dict(self.checkpoint, path=str(path))
        candidate = self._move_model()
        for arm, baseline, model in [(None, control, value), ("A", control, value),
                                     ("B", control, None), ("B", candidate, value),
                                     ("A", None, None), ("unknown", control, value)]:
            with self.subTest(arm=arm), self.assertRaisesRegex(ValueError, "policy|ablation"):
                comparison.preflight(self.godot, [20013], 30, candidate, control=baseline,
                                     value=model, ablation=arm, **self._allocation())

    def _save_model(self, name, model):
        path = self.root / name
        path.write_text(json.dumps(model))
        return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def test_spatial_value_and_shared_policy_replay(self):
        import proposal_comparison as comparison
        from ml.tests.test_c0_value import policy, reference, evidence
        from ml.tests.test_phase2_value import ValueTest
        from c0_value import fit
        from shared_reply import verify_samples
        import spatial_policy
        ValueTest.setUpClass()
        src = policy()
        src.update(input_schema="proposal_inputs_v1", source_id="fixture", datasets={"fixture": {}},
                   plan_sha256="f"*64, parent=None, ancestry=[], train_ids_sha256="d"*64, corpus_sha256="e"*64,
                   parameters=sum(p.numel() for p in spatial_policy._model(225, True).parameters()),
                   dtype="float64", hex_width=12, hex_layers=2)
        train, held = [reference(10202)], [reference(10201)]
        model, _ = fit(train, held, ValueTest.reservation, src, full=True, evidence=evidence(train, held))
        candidate = self._save_model("shared.json", src)
        value = self._save_model("spatial.json", model)
        for arm in "EF":
            folder = self.root / arm
            plan, attempt = comparison.rehearse(folder, self.godot, candidate, control=self.checkpoint,
                                                  ablation=arm, value=value, reply=candidate if arm == "F" else None)
            self.assertEqual(comparison.verify_pair(plan, folder, self.godot, 45), attempt)
            games = json.loads((folder / "rehearse.json").read_bytes())["games"]
            for game in games:
                self.assertEqual("reply" in game["history"][0], arm == "F")
        with self.assertRaisesRegex(ValueError, "shared reply"):
            comparison._Comparison(candidate, control=self.checkpoint, value=value, ablation="F", reply=self.checkpoint)
        games[0]["history"][0]["reply"]["sha256"] = "0"*64
        with self.assertRaises(ValueError):
            verify_samples(candidate, games)

    def _neural_models(self):
        from full_game_dev import digest
        policy = json.loads(Path(self.checkpoint["path"]).read_bytes())
        control = self._save_model("control.json", dict(policy, epoch=2))
        value = dict(format="c0_position_value_v1", train_sha256="a"*64, policy_sha256=digest(policy),
                     recipe=dict(seed=225, updates=150, rate=.01, decay=.01),
                     project={"weight": [[0.] * 28] * 12, "bias": [0.] * 12},
                     head={"0.weight": [[0.] * 48] * 8, "0.bias": [0.] * 8,
                           "2.weight": [[0.] * 8], "2.bias": [1.]})
        return control, self._save_model("neural.json", value)

    def test_neural_value_replays_only_with_its_source_policy(self):
        import proposal_comparison as comparison
        control, value = self._neural_models()
        plan, attempt = comparison.rehearse(self.folder, self.godot, self.checkpoint, control=control,
                                           ablation="C", value=value)
        self.assertEqual(comparison.verify_pair(plan, self.folder, self.godot, 30), attempt)
        pair = json.loads((self.folder / "rehearse.json").read_bytes())
        for game in pair["games"]:
            turn, = game["history"]
            self.assertAlmostEqual(turn["value"]["sample"]["prediction"], .7310585786)
            self.assertNotIn("reply", turn)
        for arm, candidate, baseline in [("B", self.checkpoint, control), ("C", control, self.checkpoint)]:
            with self.assertRaisesRegex(ValueError, "value"):
                comparison.rehearse(self.root / arm, self.godot, candidate, control=baseline,
                                    ablation=arm, value=value)

    def test_reply_model_replays_at_the_original_root_width(self):
        import proposal_comparison as comparison
        control, value = self._neural_models()
        reply = self._save_model("reply.json", dict(format="c0_reply_v1", hidden=[[0.]*11]*16,
                                                    output=[[0.]*17]*70))
        plan, attempt = comparison.rehearse(self.folder, self.godot, self.checkpoint, control=control,
                                           ablation="D", value=value, reply=reply)
        self.assertEqual(comparison.verify_pair(plan, self.folder, self.godot, 30), attempt)
        pair = json.loads((self.folder / "rehearse.json").read_bytes())
        for game in pair["games"]:
            turn, = game["history"]
            trace = turn["reply"]
            self.assertEqual(trace["sha256"], reply["sha256"])
            self.assertEqual(len(trace["selected"]), trace["width"])
            for team in ("challenger_group", "champion_group"):
                opts = turn["work"][game[team]]["effective_settings"]
                self.assertLessEqual(trace["width"], opts["opponent_max_plans"])
                self.assertEqual(opts.get("reply_checkpoint"), reply if team == "challenger_group" else None)
        for arm, descriptor in [("C", reply), ("D", None), ("D", value), ("D", self.checkpoint)]:
            with self.assertRaisesRegex(ValueError, "reply"):
                comparison.rehearse(self.root / arm, self.godot, self.checkpoint,
                                    control=control, ablation=arm, value=value, reply=descriptor)

    def test_value_requires_same_policy_and_valid_local_checkpoint_before_play(self):
        import proposal_comparison as comparison
        value = self._value()
        def plan(control, descriptor):
            return comparison.preflight(self.godot, [20013], 30, self.checkpoint,
                                        control=control, value=descriptor, **self._allocation())
        with self.assertRaises(ValueError):
            plan(None, value)
        matched = plan(self.checkpoint, value)
        self.assertEqual(matched["value"], value)
        settings = matched["roster"]["learned"]["settings"].copy()
        self.assertEqual(settings.pop("value_checkpoint"), value)
        self.assertEqual(settings, matched["roster"]["vanguard_sentinel"]["settings"])
        for broken in (dict(value, sha256="f"*64), self.checkpoint):
            with self.assertRaises(ValueError):
                plan(self.checkpoint, broken)

    def test_value_inference_on_actual_successor_replays_and_matches_python(self):
        import proposal_comparison as comparison
        import phase2_value
        value = self._value()
        plan, attempt = comparison.rehearse(self.folder, self.godot, self.checkpoint,
                                           control=self.checkpoint, value=value)
        self.assertFalse(attempt["failure"])
        pair = json.loads((self.folder / "rehearse.json").read_bytes())
        for game in pair["games"]:
            turn, = game["history"]
            trace = turn["value"]
            self.assertEqual(trace["sha256"], value["sha256"])
            work = turn["work"][game["challenger_group"]]
            self.assertGreater(trace["evaluations"], work["root_simulations"])
            self.assertLessEqual(trace["evaluations"], work["simulations"])
            sample = trace["sample"].copy()
            self.assertEqual(sample["state"]["observer_group"], game["challenger_group"])
            self.assertEqual(sample["turn"], 2)
            prediction = sample.pop("prediction")
            self.assertAlmostEqual(prediction, phase2_value.predict(json.loads(Path(value["path"]).read_bytes()),
                                                                   **sample))
        self.assertEqual(comparison.verify_pair(plan, self.folder, self.godot, 30), attempt)
        report = comparison.report(plan, [self.folder])
        self.assertEqual(report["paired"]["primary"]["mean"], .5)
        self.assertEqual(report["paired"]["caps_as_losses"]["mean"], 0)
        pair["games"][-1]["history"][-1]["value"]["sample"]["prediction"] = 0
        path = self.folder / "rehearse.json"
        path.write_text(json.dumps(pair))
        attempt["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        (self.folder / "attempt.json").write_text(json.dumps(attempt))
        with self.assertRaisesRegex(ValueError, "value prediction"):
            comparison.verify_pair(plan, self.folder, self.godot, 30)

    def test_live_value_failure_has_legal_rest_but_no_measured_decision(self):
        from tactical_six import initial_from_cells
        source = self.root / "opening.json"
        source.write_text(json.dumps(dict(initial=initial_from_cells([(1, 0), (3, 0), (5, 0)]))))
        result = self.root / "fallback.json"
        project = Path(__file__).resolve().parents[2] / "hex-strategy-game"
        subprocess.run([self.godot, "--headless", "--log-file", self.root / "fixture.log",
                        "--path", project, "res://tests/proposal_arena.tscn", "--", source, result,
                        self.checkpoint["path"], self.checkpoint["sha256"], "invalid_value"],
                       check=True, timeout=30)
        for seat in json.loads(result.read_bytes()).values():
            self.assertEqual(seat["fallback"], "rest")
            self.assertTrue(seat["legal"])
            self.assertFalse(seat["valid_for_measurement"])


class CommandReportTest(unittest.TestCase):
    def test_rush_boundary_death_and_matched_failure_by_faction(self):
        from phase2_comparison import commands, paired

        def state(occupants):
            return dict(command_hexes={"terran": [1, 0], "zerg": [-1, 0]},
                        groups=[dict(name="terran", units=[]), dict(name="zerg", units=[
                            dict(unit_id=i, health=1, cell=[1, 0]) for i in occupants])])

        def game(held):
            history = [dict(turn=i, state_before=state([]), state_after=state([4] if i == 5 else []))
                       for i in range(1, 6)]
            history.append(dict(turn=6, state_before=state([4]), state_after=state([4] if held else [])))
            return commands(history)

        lost, stopped = game(True), game(False)
        self.assertEqual(lost["arrival"], 5)
        self.assertEqual(lost["leader"], "zerg")
        self.assertTrue(lost["rush"])
        self.assertEqual(stopped["events"][0]["result"], "killed")
        rows = [dict(seed=1, sentinel="terran", winner="zerg", reason="command_hex_capture", command=lost),
                dict(seed=1, sentinel="zerg", winner="", reason="turn_limit", command=stopped)]
        summary = paired(rows)
        self.assertEqual(summary["primary"]["mean"], .25)
        self.assertEqual(summary["caps_as_losses"]["mean"], 0)
        self.assertEqual(summary["critical_reviews"], [dict(seed=1, defender="terran")])

    def test_defense_counts_split_each_entry_by_arm_faction_and_timing(self):
        from phase2_comparison import paired

        rows = [
            dict(seed=1, sentinel="terran", winner="", reason="turn_limit", command=dict(events=[
                dict(defender="terran", rush=True, result="killed"),
                dict(defender="terran", rush=False, result="held"),
                dict(defender="zerg", rush=False, result="departed")])),
            dict(seed=1, sentinel="zerg", winner="", reason="turn_limit", command=dict(events=[
                dict(defender="zerg", rush=True, result="censored"),
                dict(defender="terran", rush=True, result="held")]))]
        summary = paired(rows)
        self.assertEqual(summary["defense"]["learned"], dict(killed=1, held=1, censored=1, opportunities=2))
        detail = summary["defense_by_faction"]
        self.assertEqual(detail["learned"]["terran"]["early"], dict(killed=1, opportunities=1))
        self.assertEqual(detail["learned"]["terran"]["late"], dict(held=1, opportunities=1))
        self.assertEqual(detail["learned"]["zerg"]["early"], dict(censored=1, opportunities=0))
        self.assertEqual(detail["control"]["zerg"]["late"], dict(departed=1, opportunities=1))
        self.assertEqual(detail["control"]["terran"]["early"], dict(held=1, opportunities=1))
        self.assertEqual(detail["control"]["terran"]["late"], dict(opportunities=0))


class ValueParityTest(unittest.TestCase):
    def test_depth_sample_and_terminal_turn_require_matching_retained_value(self):
        from ml.tests.test_phase2_value import pair
        from phase2_comparison import verify_value_samples

        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "value.json"
        path.write_text(json.dumps(dict(format="tactical_position_value_v1", weights=[0.] * 12,
                                        train_sha256="a"*64)))
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        descriptor = dict(path=str(path), sha256=sha)
        view = pair(10202, turns=3)[0]["history"][2]["terran"]
        sample = dict(state=view["state"], inputs=view["inputs"], turn=3, prediction=.5)
        trace = dict(sha256=sha, evaluations=1, sample=sample)
        terminal = dict(sha256=sha, evaluations=0, sample={})
        games = [dict(challenger_group="terran", history=[
            dict(turn=1, value=trace), dict(turn=2, value=terminal)])]
        verify_value_samples(descriptor, games)
        for broken in (dict(trace, sha256="0"*64), dict(trace, sample={}), dict(trace, evaluations=0),
                       dict(trace, sample=dict(sample, prediction=None))):
            with self.subTest(fields=broken.keys()), self.assertRaises(ValueError):
                games[0]["history"][0]["value"] = broken
                verify_value_samples(descriptor, games)
        games[0]["history"][0]["value"] = trace
        path.write_text("{}")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            verify_value_samples(descriptor, games)
