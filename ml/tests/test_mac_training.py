"""Local command tests in a disposable checkout. Never launch a trainer or play games."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from ml.tests.test_experiment_records import REPO_ROOT, arena_planned_record


class MacTrainingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.repo = root / "checkout"
        self.private = root / "private"
        self.private.mkdir(mode=0o700)
        self.plan = self.private / "plan.json"
        self.run_dir = self.private / "trial"
        for relative in ("scripts/ai", "hex-strategy-game/tools/ai_cli.py", "ml/private_assessment.py",
                         "ml/mac_training.py", "ml/neural_supervision.py", "hex-strategy-game/tools/training_export.py",
                         "hex-strategy-game/tools/experiment_records.py", "hex-strategy-game/tools/known_datasets.json"):
            target = self.repo / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO_ROOT / relative, target)
        self.script = self.repo / "hex-strategy-game/tools/demo.gd"
        self.script.touch()
        self.engine = root / "godot"
        self.engine.write_text(f"#!{sys.executable}\n" + """
import sys
if '--version' in sys.argv:
    print("4.6.0")
elif 'res://tools/neural_policy_dataset.tscn' in sys.argv:
    import subprocess, json
    subprocess.run(["python3", "-c", "import sys"], check=True)
    args = dict(arg.split('=', 1) for arg in sys.argv if '=' in arg)
    assert args['--preset'] == 'smoke' and args['--profile'] == 'balanced' and args['--shard-count'] == '2'
    seed = int(args['--seed-base'])
    subprocess.run([sys.executable, 'hex-strategy-game/tools/training_export.py', args['--training-plan'],
                    json.dumps([seed, seed + 7919]), args['--checkpoint']], check=True, capture_output=True)
    if '--dry-run' in sys.argv:
        assert '--shard-index' not in args
        import os
        from pathlib import Path
        if os.environ.get("SIMULATE") == "replace":
            Path(args["--checkpoint"]).write_bytes(b"other")
        print('{"dry_run":true,"games":4}')
    else:
        import shutil
        from pathlib import Path
        shutil.copytree(Path(__file__).parent / "shards" / args['--shard-index'], args['--out'])
elif 'res://tools/neural_training_openings.gd' in sys.argv:
    import json
    assert sys.argv[-1] == '800000'
    print('OPENINGS=' + json.dumps([
        dict(scenario_seed=800000, base_scenario_id="mixed_force", max_turns=10,
             arena_suite_version=4, rotation_steps=3, variation_seed=3491763856, variation_passes=1),
        dict(scenario_seed=807919, base_scenario_id="fester_siege", max_turns=17,
             arena_suite_version=4, rotation_steps=2, variation_seed=1858592555, variation_passes=1),
    ]))
elif '--dry-run' in sys.argv and '--preset=diverse' in sys.argv:
    print("PRIVATE DATA")
    import json
    games = int(next(x.split("=")[1] for x in sys.argv if x.startswith("--max-games=")))
    print(json.dumps(dict(dry_run=True, games=games)))
elif '--preset=diverse' in sys.argv:
    from pathlib import Path
    games = next(x.split("=")[1] for x in sys.argv if x.startswith("--max-games="))
    out = Path(next(x[6:] for x in sys.argv if x.startswith('--out=')))
    out.mkdir(parents=True)
    (out / 'generated').write_text(games)
    import os, subprocess, time, signal
    mode = os.environ.get("SIMULATE")
    if mode in ("battery", "terminate", "hang", "suspend"):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        (out / 'pid').write_text(str(child.pid))
        if mode == "suspend":
            Path("asleep").touch()
        if mode == "battery":
            Path("battery").touch()
        if mode == "terminate":
            os.kill(os.getppid(), signal.SIGTERM)
        time.sleep(5)
elif 'res://tools/export_handwritten_value_baseline.gd' in sys.argv:
    from pathlib import Path
    assert Path(sys.argv[-2]).read_text() == 'held out'
    Path(sys.argv[-1]).write_text('scores')
else:
    raise SystemExit(1)
""")
        # Stand in for external programs and the hardware power probe only.
        launcher = self.repo / "hex-strategy-game/tools/ai_cli.py"
        launcher.write_text("""
import subprocess, plistlib, os, time, signal, sys
wall = time.time
time.time = lambda: wall() + (60 if os.path.exists("asleep") else 0)
original = subprocess.check_output
def hardware(cmd, **kwargs):
    if cmd[0] == "/usr/sbin/ioreg":
        if os.getenv("SIMULATE") == "final" and os.path.isfile(os.path.join(sys.argv[3], "trial/assessment.json")):
            os.kill(os.getpid(), signal.SIGTERM)
        connected = not os.path.exists("battery")
        return plistlib.dumps([dict(ExternalConnected=connected, ExternalChargeCapable=connected)])
    if cmd[0] == "/usr/bin/pmset":
        return "Now drawing from 'AC Power'"
    return original(cmd, **kwargs)
subprocess.check_output = hardware
""" + launcher.read_text())
        modules = self.repo / "ml/value_model"
        modules.mkdir()
        (modules / "merge_generation_shards.py").write_text("""
import json, hashlib
def merge_self_play(root, output, *, training_plan):
    count = int((root / "0/generated").read_text())
    output.mkdir()
    plan = json.loads(training_plan.read_bytes())
    receipt = dict(experiment_id=plan["record"]["experiment_id"], ancestry=[],
                   code_revision=plan["record"]["frozen_conditions"]["code_revision"],
                   plan_sha256=hashlib.sha256(training_plan.read_bytes()).hexdigest())
    games = [dict(scenario_id=str(i), labeled=True) for i in range(count)]
    result = dict(games_requested=count, games_failed=0, games_labeled=count, trace_count=count,
                  generation_shards=1, games=games, training_export=receipt)
    (output / 'manifest.json').write_text(json.dumps(result))
    return result
""")
        split = """
import sys, json, os
from pathlib import Path
def arg(name):
    return sys.argv[sys.argv.index('--' + name) + 1]
assert arg('validation-fraction') == '0.25' and arg('seed') == '0'
assert arg('split-key') == 'source.base_scenario_id'
assert Path(arg('data')).parent.name == 'self_play'
"""
        (modules / "export_validation_examples.py").write_text(split + """
Path(arg('output')).write_text('held out')
""")
        (modules / "train.py").write_text(split + """
assert Path(arg('handwritten-baseline')).read_text() == 'scores'
assert arg('device') == 'cpu' and os.environ["OMP_NUM_THREADS"] == "1"
Path(arg('output')).write_text('PRIVATE DATA')
print(json.dumps(dict(validation_examples=6, eval_mse=.75, validation_conflicting_input_groups=0,
                      eval_nonterminal_examples=4, neural_eval_sign_accuracy_nonterminal=.25,
                      handwritten_eval_sign_accuracy_nonterminal=.5)))
""")
        (modules / "train_ranked.py").write_text("""
import argparse, json, sys, os
from pathlib import Path
from ml import neural_supervision
parser = argparse.ArgumentParser()
neural_supervision.add_inputs(parser)
for option in ("data", "ranking-data", "output", "epochs", "split-key", "validation-fraction", "device"):
    parser.add_argument("--" + option, required=True)
parser.add_argument("--preflight-only", action="store_true")
args = parser.parse_args()
assert args.device == "cpu" and args.validation_fraction == "0.5" and args.split_key == "source.base_scenario_id"
pairs = Path(args.ranking_data)
if os.environ.get("SIMULATE") == "tamper":
    pairs.write_bytes(pairs.read_bytes().replace(b"mixed_force", b"forged"))
_, verified = neural_supervision.verified_inputs(args)
assert len({p['source']['base_scenario_id'] for p in verified}) == 2
marker = pairs.parent / "verified"
if args.preflight_only:
    marker.touch()
else:
    assert marker.exists()
    Path(args.output).write_text("PRIVATE DATA")
    print(json.dumps(dict(validation_examples=8, eval_mse=.5, validation_conflicting_input_groups=0,
                          validation_ranking_pairs=1, eval_ranking_accuracy=1., eval_ranking_loss=.25)))
""")
        self.engine.chmod(0o700)
        for args in (["init", "-q"], ["add", "."],
                     ["-c", "user.name=test", "-c", "user.email=test@localhost", "commit", "-qm", "fixture"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        record = arena_planned_record()
        record["frozen_conditions"].update(code_revision="git:" + revision, rules_version=revision,
                                            fixture_or_seed_source="validation")
        record["frozen_conditions"]["execution"].update(worker_count=1, runner_type="local", hardware="mac")
        record["pipeline"]["training_source_ids"] = ["diverse-variations"]
        record["data_sources"] = [
            {"source_id": "validation", "role": "unfamiliar_evaluation"},
            {"source_id": "diverse-variations", "role": "self_play_training"},
        ]
        self.plan.write_text(json.dumps({
            "record": record, "source_id": "diverse-variations", "ancestry": [],
            "registry": {"datasets": [{"source_id": "validation", "pool": "validation", "seeds": [777]}]},
        }))
        self.plan.chmod(0o600)

    def command(self, *args, simulate="", kind="value"):
        result = subprocess.run(["scripts/ai", "train-local", kind, self.private, "--attempt", "trial", *args],
                                cwd=self.repo, capture_output=True, text=True, timeout=15,
                                env=dict(os.environ, PYTHON=sys.executable, GODOT=str(self.engine), SIMULATE=simulate))
        self.assertNotIn("PRIVATE DATA", result.stdout + result.stderr)
        self.assertNotIn(str(self.private), result.stdout + result.stderr)
        return result

    def test_default_validates_without_generation(self):
        result = self.command()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["dry_run"])
        self.assertEqual((report["games"], report["seconds"], report["incremental_usd"]), (46, 3600, 0))
        self.assertFalse(self.run_dir.exists())
        uid = self.script.with_suffix(".gd.uid")
        uid.write_text("uid://bvu8zlyld23bv\n")
        self.assertEqual(self.command().returncode, 0)
        uid.write_text("unrelated")
        self.assertNotEqual(self.command().returncode, 0)

    def test_refuses_unsafe_plans_and_calibration_approval(self):
        self.assertNotEqual(self.command("--approve-training", "calibration").returncode, 0)
        self.assertNotEqual(self.command("--seconds", "3601").returncode, 0)
        self.assertNotEqual(self.command("--attempt", "../escape").returncode, 0)
        self.plan.chmod(0o644)
        self.assertNotEqual(self.command().returncode, 0)
        self.plan.chmod(0o600)
        (self.repo / "dirty").touch()
        self.assertNotEqual(self.command().returncode, 0)
        self.assertFalse(self.run_dir.exists())

    def test_one_approval_yields_one_private_assessment(self):
        approval = json.loads(self.command().stdout)["approval_digest"]
        args = ["--approve-training", approval]
        self.assertNotEqual(self.command(*args, "--epochs", "2").returncode, 0)
        result = self.command(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        assessment = self.run_dir / "assessment.json"
        self.assertTrue(assessment.is_file())
        self.assertEqual(assessment.stat().st_mode & 0o777, 0o600)
        data = json.loads(assessment.read_bytes())
        self.assertFalse(data["promotion_eligible"])
        self.assertEqual(data["metrics"]["handwritten_eval_sign_accuracy_nonterminal"], .5)
        self.assertEqual(json.loads((self.run_dir / "status.json").read_bytes())["status"], "complete")
        self.assertNotEqual(self.command(*args).returncode, 0)

    def test_smaller_value_run_binds_game_count(self):
        args = ["--max-games", "14"]
        result = self.command(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["games"], 14)
        approval = ["--approve-training", report["approval_digest"]]
        self.assertNotEqual(self.command(*approval).returncode, 0)
        self.assertNotEqual(self.command("--max-games", "15").returncode, 0)
        self.assertFalse(self.run_dir.exists())
        result = self.command(*args, *approval)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((self.run_dir / "approval.json").read_bytes())["games"], 14)

    def test_signal_during_final_power_probe_prevents_completion(self):
        approval = json.loads(self.command().stdout)["approval_digest"]
        result = self.command("--approve-training", approval, simulate="final")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.run_dir / "assessment.json").exists())
        self.assertEqual(json.loads((self.run_dir / "status.json").read_bytes())["status"], "incomplete")

    def test_suspend_counts_toward_whole_attempt_timeout(self):
        status = self.interrupted("suspend")
        self.assertGreaterEqual(status["elapsed_seconds"], 60)

    def interrupted(self, mode, seconds="8"):
        args = ["--seconds", seconds]
        approval = json.loads(self.command(*args).stdout)["approval_digest"]
        result = self.command(*args, "--approve-training", approval, simulate=mode)
        self.assertNotEqual(result.returncode, 0)
        pid = int((self.run_dir / "shards/0/pid").read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        status = json.loads((self.run_dir / "status.json").read_bytes())
        self.assertEqual(status["status"], "incomplete")
        self.assertFalse((self.run_dir / "assessment.json").exists())
        return status

    def test_termination_stops_the_process_group(self):
        self.interrupted("terminate")

    def test_power_loss_stops_the_process_group(self):
        self.interrupted("battery")

    def test_whole_attempt_timeout_stops_the_process_group(self):
        status = self.interrupted("hang", "2")
        self.assertLess(status["elapsed_seconds"], 4)

    def ranked_inputs(self):
        from ml.tests.test_training_export import TrainingExportTests
        fixture = TrainingExportTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.plan["record"]["frozen_conditions"].update({
            key: value for key, value in json.loads(self.plan.read_bytes())["record"]["frozen_conditions"].items()
            if key in ("code_revision", "rules_version", "execution")
        })
        self.plan.write_text(json.dumps(fixture.plan))
        self.checkpoint = self.private / "checkpoint.pt"
        self.checkpoint.write_bytes(fixture.checkpoint.read_bytes())
        self.seed = self.private / "seed-base"
        self.seed.write_text("800000\n")
        for path in (self.checkpoint, self.seed):
            path.chmod(0o600)
        return fixture.plan

    def test_ranked_dry_run_binds_both_openings_and_ancestry(self):
        plan = self.ranked_inputs()
        self.assertNotEqual(self.command("--max-games", "14", kind="ranked").returncode, 0)
        result = self.command(kind="ranked")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["games"], 4)
        self.checkpoint.write_bytes(b"wrong")
        self.assertNotEqual(self.command(kind="ranked").returncode, 0)
        self.checkpoint.write_bytes(b"fixture")
        plan["ancestry"][0]["parent"] = "a" * 64
        self.plan.write_text(json.dumps(plan))
        self.assertNotEqual(self.command(kind="ranked").returncode, 0)
        plan["ancestry"][0]["parent"] = None
        plan["registry"]["datasets"][0]["seeds"] = [807919]
        self.plan.write_text(json.dumps(plan))
        self.assertNotEqual(self.command(kind="ranked").returncode, 0)
        self.assertFalse(self.run_dir.exists())

    def run_ranked(self, simulate=""):
        from ml.tests.test_training_export import TrainingExportTests
        self.ranked_inputs()
        receipt = subprocess.check_output([
            sys.executable, "hex-strategy-game/tools/training_export.py", self.plan,
            "[800000,807919]", self.checkpoint,
        ], cwd=self.repo, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        TrainingExportTests.write_neural_shards(self.engine.parent / "shards", json.loads(receipt))
        approval = json.loads(self.command(kind="ranked").stdout)["approval_digest"]
        return self.command("--approve-training", approval, kind="ranked", simulate=simulate)

    def test_ranked_assessment_records_generator_and_verified_pairs(self):
        from unittest.mock import patch
        wrong = self.engine.parent / "python3"
        wrong.write_text("#!/bin/sh\nexit 1\n")
        wrong.chmod(0o700)
        with patch.dict(os.environ, PATH=str(wrong.parent) + os.pathsep + os.environ["PATH"]):
            result = self.run_ranked()
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in (self.plan, self.checkpoint, self.seed):
            staged = self.run_dir / path.name
            self.assertEqual(staged.stat().st_mode & 0o777, 0o400)
            self.assertEqual(staged.read_bytes(), path.read_bytes())
        assessment = json.loads((self.run_dir / "assessment.json").read_bytes())
        self.assertEqual(assessment["metrics"]["validation_ranking_pairs"], 1)
        self.assertEqual(assessment["generator_ancestry"], [json.loads(self.plan.read_bytes())["ancestry"][0]["sha256"]])
        self.assertIsNone(assessment["training_parent_sha256"])

    def test_ranked_rechecks_pairs_from_original_shards(self):
        result = self.run_ranked("tamper")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ranking provenance differs", (self.run_dir / "run.log").read_text())
        self.assertFalse((self.run_dir / "ranked.pt").exists())
        self.assertFalse((self.run_dir / "assessment.json").exists())

    def test_ranked_approval_freezes_private_files(self):
        self.ranked_inputs()
        approval = json.loads(self.command(kind="ranked").stdout)["approval_digest"]
        for path in (self.seed, self.checkpoint):
            original = path.read_bytes()
            path.write_bytes(original.rstrip() if path == self.seed else b"other")
            self.assertNotEqual(self.command("--approve-training", approval, kind="ranked").returncode, 0)
            self.assertFalse(self.run_dir.exists())
            path.write_bytes(original)
            target = path.with_suffix(".linked")
            path.rename(target)
            path.symlink_to(target)
            self.assertNotEqual(self.command(kind="ranked").returncode, 0)
            path.unlink()
            target.rename(path)
        result = self.command("--approve-training", approval, kind="ranked", simulate="replace")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.run_dir / "shards").exists())
