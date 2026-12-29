import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ml.tests.test_experiment_records import arena_planned_record, REPO_ROOT


PROJECT = REPO_ROOT / "hex-strategy-game"


class TrainingExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.checkpoint = self.root / "synthetic.pt"
        self.checkpoint.write_bytes(b"fixture")
        self.digest = hashlib.sha256(b"fixture").hexdigest()
        record = arena_planned_record()
        self.revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
        record["frozen_conditions"].update(code_revision="git:" + self.revision, rules_version=self.revision)
        record["frozen_conditions"]["fixture_or_seed_source"] = "validation"
        record["frozen_conditions"]["challenger"]["model_or_checkpoint"] = self.digest
        record["pipeline"]["training_source_ids"] = ["new", "old"]
        record["data_sources"] = [
            {"source_id": "validation", "role": "unfamiliar_evaluation"},
            {"source_id": "new", "role": "self_play_training"},
            {"source_id": "old", "role": "self_play_training"},
        ]
        self.plan = {
            "record": record,
            "registry": {"datasets": [
                {"source_id": "validation", "pool": "validation", "seeds": [777]},
                {"source_id": "new", "pool": "development", "training": True, "seeds": [800000, 807919]},
                {"source_id": "old", "pool": "development", "training": True, "seeds": [888]},
            ]},
            "source_id": "new",
            "ancestry": [{"sha256": self.digest, "parent": None, "sources": ["old"]}],
        }

    def validate(self, seeds=(800000, 807919)):
        path = self.root / "plan.json"
        path.write_text(json.dumps(self.plan))
        return subprocess.run([
            sys.executable, PROJECT / "tools/training_export.py", path,
            json.dumps(list(seeds)), self.checkpoint,
        ], capture_output=True, text=True)

    def test_only_explicit_disjoint_training_starts(self):
        result = self.validate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["source_id"], "new")
        for seeds in ((), (1701, 9620), (800000, 777), (888, 807919)):
            with self.subTest(seeds=seeds):
                self.assertNotEqual(self.validate(seeds).returncode, 0)
        source = self.plan["registry"]["datasets"][1]
        for pool in ("development", "validation", "sealed", "human"):
            source.update(pool=pool, training=False)
            self.assertNotEqual(self.validate().returncode, 0)
        source.update(pool="development", training=True, seeds=[1701, 9620])
        self.assertNotEqual(self.validate((1701, 9620)).returncode, 0)

    def test_preflight_binds_revision_and_rules_to_checkout(self):
        result = self.validate()
        self.assertEqual(result.returncode, 0, result.stderr)
        frozen = self.plan["record"]["frozen_conditions"]
        for key, wrong in (("code_revision", "git:" + "0" * 40), ("rules_version", "stale")):
            with self.subTest(key=key):
                original = frozen[key]
                frozen[key] = wrong
                self.assertNotEqual(self.validate().returncode, 0)
                frozen[key] = original
        self.assertEqual(json.loads(result.stdout)["code_revision"], "git:" + self.revision)

    def test_checkpoint_bytes_and_complete_parent_chain(self):
        first = self.plan["ancestry"][0]
        first["parent"] = "b" * 64
        self.assertNotEqual(self.validate().returncode, 0)
        parent = {"sha256": "b" * 64, "parent": None, "sources": ["old"]}
        self.plan["ancestry"].append(parent)
        self.assertEqual(self.validate().returncode, 0)
        parent["parent"] = self.digest
        self.assertNotEqual(self.validate().returncode, 0)
        parent.update(parent=None, sources=["validation"])
        self.assertNotEqual(self.validate().returncode, 0)
        parent.update(sources=["old"])
        self.checkpoint.write_bytes(b"changed")
        self.assertNotEqual(self.validate().returncode, 0)

    def export(self, scene, *args):
        if not os.getenv("GODOT"):
            self.skipTest("set GODOT to run exporter fixtures after project import")
        plan = self.root / "plan.json"
        plan.write_text(json.dumps(self.plan))
        return subprocess.run([
            os.environ["GODOT"], "--headless", "--path", PROJECT, "--log-file", self.root / "log",
            f"res://tools/{scene}_dataset.tscn", "--", f"--training-plan={plan}",
            f"--out={self.root}/output", *args,
        ], env=dict(os.environ, PYTHON=sys.executable), capture_output=True, text=True, timeout=60)

    def test_neural_export_requires_explicit_movable_seed(self):
        result = self.export("neural_policy", "--preset=smoke", "--dry-run", "--profile=invalid",
                             f"--checkpoint={self.checkpoint}")
        self.assertIn("training seed", result.stderr)
        self.assertNotEqual(result.returncode, 0)

    def neural_shards(self):
        if not os.getenv("GODOT"):
            # The Python-only CI job has no game engine. Use the two descriptors
            # captured from the suite, independent of the synthetic shard data.
            self.enterContext(patch("ml.neural_supervision._openings", return_value=[
                dict(scenario_seed=800000, base_scenario_id="mixed_force", max_turns=10,
                     arena_suite_version=4, rotation_steps=3, variation_seed=3491763856, variation_passes=1),
                dict(scenario_seed=807919, base_scenario_id="fester_siege", max_turns=17,
                     arena_suite_version=4, rotation_steps=2, variation_seed=1858592555, variation_passes=1),
            ]))
        receipt = json.loads(self.validate().stdout)
        shards = self.root / "shards"
        self.merged = self.root / "merged"
        self.inputs = dict(shards=shards, training_plan=self.root / "plan.json",
                           checkpoint=self.checkpoint, seed_base=800000)
        self.write_neural_shards(shards, receipt)

    @staticmethod
    def write_neural_shards(shards, receipt):
        for index, (seed, family) in enumerate([(800000, "mixed_force"), (807919, "fester_siege")]):
            folder = shards / str(index)
            folder.mkdir(parents=True)
            rows = []
            games = []
            for seat in ("terran", "zerg"):
                game = f"{family}-s{seed}-challenger-{seat}"
                games.append(dict(game_id=game, pair_id=f"{family}-s{seed}", neural_group=seat,
                                  base_scenario_id=family, valid=True, status="terminal", winner=seat,
                                  turns_played=1, example_count=4))
                for turn in (0, 1):
                    for group, opponent in (("terran", "zerg"), ("zerg", "terran")):
                        source = dict(training_export=receipt, base_scenario_id=family,
                                      scenario_seed=seed, neural_group=seat, arena_preset="smoke",
                                      data_policy="neural_vs_handwritten", arena_suite_version=4,
                                      arena_profile="balanced", rotation_steps=3 - index,
                                      variation_seed=(3491763856, 1858592555)[index],
                                      variation_passes=1, max_turns=(10, 17)[index],
                                      handwritten_group="zerg" if seat == "terran" else "terran",
                                      perspective_policy="neural" if group == seat else "handwritten",
                                      opponent_policy="neural" if opponent == seat else "handwritten")
                        if turn:
                            source["previous_orders"] = {
                                "terran": ("a" if seat == "terran" else "b") * 64, "zerg": "c" * 64,
                            }
                        rows.append(dict(
                            schema_version=1, game_id=game, source=source, target_kind="terminal_value",
                            scenario_id=f"arena_{family}_s{seed}", perspective_group=group, opponent_group=opponent, turn_index=turn,
                            terminal=bool(turn), winner=seat, outcome=1 if seat == group else -1,
                            state=dict(observer_group=group, groups=[], hex_radius=3 + int(turn and seat == "terran")),
                        ))
            data = "".join(json.dumps(row) + "\n" for row in rows).encode()
            (folder / "examples.jsonl").write_bytes(data)
            (folder / "manifest.json").write_text(json.dumps(dict(
                training_export=receipt, value_sha256=hashlib.sha256(data).hexdigest(),
                shard_count=2, shard_index=index, preset="smoke", data_policy="neural_vs_handwritten",
                manifest_schema_version=1, games_unlabeled=0, games_requested=2, example_count=len(rows),
                games=games, games_failed=0, games_labeled=2, seed_base=800000, profile="balanced",
            )))

    def ranked_preflight(self):
        from ml.value_model.train_ranked import build_parser, train
        return train(build_parser().parse_args([
            "--preflight-only", "--data", str(self.merged / "examples.jsonl"),
            "--ranking-data", str(self.merged / "ranking_pairs.jsonl"),
            "--split-key", "source.base_scenario_id",
            *(f"--{key.replace('_', '-')}={value}" for key, value in self.inputs.items()),
        ]))

    def test_verified_pairs(self):
        from ml.neural_supervision import merge
        self.neural_shards()
        merge(output=self.merged, **self.inputs)
        result = self.ranked_preflight()
        self.assertEqual((result["train_ranking_pairs"], result["validation_ranking_pairs"]), (1, 1))
        self.assertEqual(result["train_examples"], 8)
        pairs = [json.loads(line) for line in (self.merged / "ranking_pairs.jsonl").read_text().splitlines()]
        self.assertEqual(pairs[0]["better_outcome"], 1)
        self.assertEqual(pairs[0]["worse_outcome"], -1)
        self.assertEqual(pairs[0]["source"]["training_export"]["ancestry"], self.plan["ancestry"])

    def test_rejects_tampered_pairs_even_with_recomputed_digest(self):
        from ml.neural_supervision import merge
        self.neural_shards()
        merge(output=self.merged, **self.inputs)
        path = self.merged / "ranking_pairs.jsonl"
        original = path.read_bytes()
        manifest = self.merged / "manifest.json"
        for old, new in [(b"neural_vs_handwritten", b"arena_hard_negative"),
                         (b"mixed_force", b"fester_siege"), (self.digest.encode(), b"0" * 64)]:
            with self.subTest(field=old):
                edited = original.replace(old, new)
                self.assertNotEqual(original, edited)
                path.write_bytes(edited)
                meta = json.loads(manifest.read_text())
                meta["pair_sha256"] = hashlib.sha256(edited).hexdigest()
                manifest.write_text(json.dumps(meta, sort_keys=True) + "\n")
                with self.assertRaisesRegex(ValueError, "ranking provenance"):
                    self.ranked_preflight()

    def test_merge_refuses_unverified_sources(self):
        from ml.neural_supervision import merge
        self.neural_shards()
        directory = self.inputs["shards"] / "0"
        path = directory / "examples.jsonl"
        original = path.read_bytes()
        manifest = directory / "manifest.json"
        meta = json.loads(manifest.read_text())
        for old, new in [(b"neural_vs_handwritten", b"arena_hard_negative"),
                         (b"mixed_force", b"fester_siege"), (self.digest.encode(), b"0" * 64),
                         (b"smoke", b"full"), (b"800000", b"1701"), (b"terminal_value", b"proposal")]:
            with self.subTest(field=old):
                edited = original.replace(old, new)
                self.assertNotEqual(original, edited)
                path.write_bytes(edited)
                meta["value_sha256"] = hashlib.sha256(edited).hexdigest()
                manifest.write_text(json.dumps(meta))
                with self.assertRaises(ValueError):
                    merge(output=self.merged, **self.inputs)
                self.assertFalse(self.merged.exists())
        path.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "digest"):
            merge(output=self.merged, **self.inputs)

    def test_neural_rows_must_match_the_opening_and_seat_after_rehash(self):
        from ml.neural_supervision import merge
        self.neural_shards()
        merge(output=self.merged, **self.inputs)
        directory = self.inputs["shards"] / "1"
        path = directory / "examples.jsonl"
        original = path.read_bytes()
        manifest = directory / "manifest.json"
        meta = json.loads(manifest.read_text())
        for key, value in (("scenario_id", "arena_mixed_force_s1701"), ("arena_profile", "wrong"),
                           ("arena_suite_version", -1), ("handwritten_group", "terran"),
                           ("perspective_policy", "arena_hard_negative"), ("opponent_policy", "neural"),
                           ("rotation_steps", 4), ("variation_seed", 123), ("max_turns", 10)):
            with self.subTest(key=key):
                rows = [json.loads(line) for line in original.splitlines()]
                for row in rows if key in ("rotation_steps", "variation_seed") else [rows[2]]:
                    (row if key == "scenario_id" else row["source"])[key] = value
                path.write_text("".join(json.dumps(row) + "\n" for row in rows))
                meta["value_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                manifest.write_text(json.dumps(meta))
                with self.assertRaisesRegex(ValueError, "neural training source"):
                    merge(output=self.root / "invalid", **self.inputs)
                with self.assertRaisesRegex(ValueError, "neural training source"):
                    self.ranked_preflight()

    def test_neural_openings_match_godot_for_every_seed_residue(self):
        from ml.neural_supervision import _openings
        if not os.getenv("GODOT"):
            self.skipTest("set GODOT after project import")
        families = ("mixed_force", "hydra_crossfire", "medic_hold", "scout_kite",
                    "worker_screen", "baneling_flank", "attrition", "fester_siege")
        bases = range(800000, 800008)
        actual = _openings(*bases)
        self.assertEqual([(row["scenario_seed"], row["base_scenario_id"]) for row in actual],
                         [(seed, families[seed % 8]) for base in bases for seed in (base, base + 7919)])

    def test_pairs_need_shared_parent_observations(self):
        from ml.neural_supervision import merge
        self.neural_shards()
        folder = self.inputs["shards"] / "1"
        data = folder / "examples.jsonl"
        manifest = folder / "manifest.json"
        rows = [json.loads(line) for line in data.read_text().splitlines()]
        rows[4]["state"]["hex_radius"] = 7
        data.write_text("".join(json.dumps(row) + "\n" for row in rows))
        meta = json.loads(manifest.read_text())
        meta["value_sha256"] = hashlib.sha256(data.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError, "parent"):
            merge(output=self.merged, **self.inputs)

    def test_pairs_need_shared_response_in_both_splits(self):
        from ml.neural_supervision import merge
        self.neural_shards()
        folder = self.inputs["shards"] / "1"
        data = folder / "examples.jsonl"
        manifest = folder / "manifest.json"
        data.write_bytes(data.read_bytes().replace(b"c" * 64, b"d" * 64, 2))
        meta = json.loads(manifest.read_text())
        meta["value_sha256"] = hashlib.sha256(data.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(meta))
        merge(output=self.merged, **self.inputs)
        with self.assertRaisesRegex(ValueError, "both splits"):
            self.ranked_preflight()

    def test_ranked_preflight_rechecks_shard_game_provenance(self):
        from ml.neural_supervision import merge
        self.neural_shards()
        merge(output=self.merged, **self.inputs)
        manifest = self.inputs["shards"] / "0" / "manifest.json"
        meta = json.loads(manifest.read_text())
        meta["games"][0]["game_id"] = "unverified-prior-continuation"
        manifest.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError, "game manifest"):
            self.ranked_preflight()

    def test_neural_dispatch_rejects_empty_shards_and_bad_ancestry(self):
        args = ("--preset=smoke", "--dry-run", "--seed-base=800000", f"--checkpoint={self.checkpoint}")
        self.assertNotEqual(self.export("neural_policy", *args, "--shard-count=3").returncode, 0)
        self.plan["ancestry"][0]["parent"] = "b" * 64
        self.assertNotEqual(self.export("neural_policy", *args).returncode, 0)
        self.plan["ancestry"][0]["parent"] = None
        self.checkpoint.write_bytes(b"changed")
        self.assertNotEqual(self.export("neural_policy", *args).returncode, 0)
        self.assertFalse((self.root / "output").exists())

    def test_neural_dry_run_checks_expanded_openings_before_sharding(self):
        args = ("--preset=smoke", "--dry-run", "--seed-base=800000", f"--checkpoint={self.checkpoint}")
        result = self.export("neural_policy", *args, "--shard-count=2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"games":4', result.stdout)
        self.assertIn('"incremental_usd":0', result.stdout)
        self.assertFalse((self.root / "output").exists())
        self.plan["registry"]["datasets"][1]["seeds"] = [800000]
        self.assertNotEqual(self.export("neural_policy", *args, "--shard-count=2").returncode, 0)
        self.assertNotEqual(self.export("neural_policy", *args, "--preset=fast").returncode, 0)

    def test_smoke_fixture_reproduces_observations_and_labels_without_training_rows(self):
        def generate():
            result = self.export("self_play", "--preset=smoke", "--rules-version=fixture")
            self.assertEqual(result.returncode, 0, result.stderr)
            out = self.root / "output"
            manifest = json.loads((out / "manifest.json").read_text())
            self.assertEqual((out / "examples.jsonl").read_text(), "")
            data = (out / "diagnostic.jsonl").read_bytes()
            self.assertEqual(manifest["value_sha256"], hashlib.sha256(data).hexdigest())
            rows = [json.loads(line) for line in data.splitlines()]
            self.assertEqual({row["outcome"] for row in rows}, {-1, 1})
            for row in rows:
                self.assertEqual(row["state"]["observer_group"], row["perspective_group"])
                self.assertEqual(row["target_kind"], "terminal_value")
                self.assertNotIn("submitted_actions", row["state"])
            trace = json.loads((out / "traces.jsonl").read_text())
            self.assertTrue(trace["replay"]["result"]["source_final_state_matches"])
            return data, trace["replay"]

        self.assertEqual(generate(), generate())

    def handwritten_plan(self):
        record = self.plan["record"]
        record["pipeline"]["training_source_ids"] = ["diverse-variations"]
        record["data_sources"] = [record["data_sources"][0],
                                  {"source_id": "diverse-variations", "role": "self_play_training"}]
        self.plan.update(source_id="diverse-variations", ancestry=[])

    def test_self_play_dry_run_expands_only_seeded_jobs(self):
        self.handwritten_plan()
        args = ("--dry-run", f"--rules-version={self.revision}")
        result = self.export("self_play", "--preset=diverse", "--shard-count=4", "--shard-index=3", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"games":46', result.stdout)
        self.assertFalse((self.root / "output").exists())
        self.assertNotEqual(self.export("self_play", *args).returncode, 0)
        self.assertNotEqual(self.export("self_play", "--preset=starter", *args).returncode, 0)

        self.plan["registry"]["datasets"][0]["seeds"] = [11]
        result = self.export("self_play", "--preset=diverse", "--shard-count=4", "--shard-index=3", *args)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "output").exists())

    def test_handwritten_merge_binds_receipts_to_private_plan(self):
        from ml.value_model.export_validation_examples import export_validation_examples
        from ml.value_model.data import load_jsonl_examples, split_examples_by_group
        from ml.value_model.merge_generation_shards import merge_self_play

        self.handwritten_plan()
        plan = self.root / "plan.json"
        plan.write_text(json.dumps(self.plan))
        receipt = json.loads(subprocess.check_output([
            sys.executable, PROJECT / "tools/training_export.py", plan, "[31,11]", "",
        ]))
        root = self.root / "shards"
        output = self.root / "merged"
        for index, (family, seed) in enumerate((("scout_kite", 31), ("hydra_crossfire", 11))):
            directory = root / str(index)
            directory.mkdir(parents=True)
            game_id = f"{family.replace('_', '-')}-fast-s{seed}"
            settings = dict(budget_profile="fast", rotation_steps=1, variation_seed=seed,
                            training_variant=False, policy_replay=False, policy_exploration_profile="greedy",
                            policy_exploration_seed=0, max_turns=8, own_max_plans=2, opponent_max_plans=2,
                            turn_limit_winner="")
            result = dict(game_id=game_id, winner="terran", status="terminal", turns_played=1,
                          termination_reason="elimination")
            game = dict(settings, **result, scenario_id=family, valid=True, labeled=True, example_count=4)
            source = dict(settings, training_export=receipt, base_scenario_id=family,
                          rules_version=self.revision, dataset_preset="diverse", self_play_suite_version=5,
                          self_play_diversity_version=2, max_actions_per_unit=8, training_start_turn=0)
            rows = [dict(game_id=game_id, source=source, target_kind="terminal_value", schema_version=1,
                         scenario_id="training_" + family, perspective_group=group, opponent_group=opponent,
                         turn_index=turn, terminal=bool(turn), winner="terran", state=dict(observer_group=group),
                         outcome=1 if group == "terran" else -1)
                    for turn in (0, 1) for group, opponent in (("terran", "zerg"), ("zerg", "terran"))]
            data = "".join(json.dumps(row) + "\n" for row in rows).encode()
            (directory / "examples.jsonl").write_bytes(data)
            (directory / "traces.jsonl").write_text(json.dumps(dict(result, source=source)))
            (directory / "manifest.json").write_text(json.dumps({
                "shard_count": 2, "shard_index": index, "shard_key": "game_id",
                "training_export": receipt, "value_sha256": hashlib.sha256(data).hexdigest(),
                "example_count": 4, "games_requested": 1, "games_failed": 0,
                "self_play_suite_version": 5, "self_play_diversity_version": 2, "games_labeled": 1, "games": [game],
                "preset_jobs_considered": 2, "rules_version": self.revision, "preset": "diverse",
            }))
        merged = merge_self_play(root, output, training_plan=plan)
        self.assertEqual(merged["generation_shards"], 2)
        self.assertEqual(merged["value_sha256"], hashlib.sha256((output / "examples.jsonl").read_bytes()).hexdigest())

        data_path = output / "examples.jsonl"
        held_out = self.root / "validation.jsonl"
        key = "source.base_scenario_id"
        self.assertEqual(export_validation_examples(data_path, held_out, 0.25, key, 0), 2)
        train, validation = split_examples_by_group(load_jsonl_examples(data_path), 0.25, 0, key)
        self.assertEqual(load_jsonl_examples(held_out), [row for row in validation if not row["terminal"]])
        self.assertEqual(train[0]["source"]["base_scenario_id"], "scout_kite")
        self.assertEqual(validation[0]["source"]["base_scenario_id"], "hydra_crossfire")

        # All shard receipts still match each other, but the approved bytes changed.
        plan.write_text(json.dumps(self.plan, indent=2))
        with self.assertRaisesRegex(ValueError, "receipt"):
            merge_self_play(root, output, training_plan=plan)
        plan.write_text(json.dumps(self.plan))
        manifest = json.loads((directory / "manifest.json").read_text())
        manifest["training_export"]["experiment_id"] = "different-plan"
        (directory / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "training_export"):
            merge_self_play(root, output, training_plan=plan)

        # Rehash a row that claims a different family from its game.
        manifest["training_export"] = receipt
        for key, value in (("base_scenario_id", "counterfeit"), ("scenario_id", "arena_mixed_force_s1701"),
                           ("policy_exploration_profile", "arena_hard_negative"), ("opponent_group", "terran"),
                           ("outcome", -1), ("winner", "zerg"), ("self_play_suite_version", -1)):
            with self.subTest(key=key):
                edited = [json.loads(line) for line in data.splitlines()]
                row = edited[0]
                (row["source"] if key in source else row)[key] = value
                payload = "".join(json.dumps(row) + "\n" for row in edited).encode()
                (directory / "examples.jsonl").write_bytes(payload)
                manifest["value_sha256"] = hashlib.sha256(payload).hexdigest()
                (directory / "manifest.json").write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, "labeled game"):
                    merge_self_play(root, output, training_plan=plan)

    def test_handwritten_replay_without_divergence_requires_exact_sentinel(self):
        from ml.value_model.merge_generation_shards import _check_handwritten_rows
        settings = dict(budget_profile="fast", rotation_steps=1, variation_seed=510101,
                        training_variant=True, policy_replay=True, policy_exploration_profile="light",
                        policy_exploration_seed=520101, max_turns=10, own_max_plans=2, opponent_max_plans=2,
                        turn_limit_winner="")
        result = dict(game_id="procedural-mixed-force-fast-s510101-r1-policy-light-p520101",
                      winner="terran", status="terminal", turns_played=1, termination_reason="elimination")
        game = dict(settings, **result, scenario_id="mixed_force", valid=True, labeled=True, example_count=0)
        manifest = dict(games=[game], games_labeled=1, games_failed=0, training_export={},
                        rules_version=self.revision, self_play_suite_version=5, self_play_diversity_version=2)
        source = dict(settings, training_export={}, base_scenario_id="mixed_force",
                      rules_version=self.revision, dataset_preset="diverse", self_play_suite_version=5,
                      self_play_diversity_version=2, max_actions_per_unit=8, training_start_turn=-1)
        trace = dict(result, source=source)
        _check_handwritten_rows(manifest, [trace], [])
        for start in (-2, -1.0, 2):
            with self.subTest(start=start), self.assertRaisesRegex(ValueError, "invalid labeled game"):
                source["training_start_turn"] = start
                _check_handwritten_rows(manifest, [trace], [])
