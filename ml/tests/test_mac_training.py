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
                         "ml/mac_training.py"):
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
elif '--dry-run' in sys.argv and '--preset=diverse' in sys.argv:
    print("PRIVATE DATA")
    print('{"dry_run":true,"games":46}')
elif '--preset=diverse' in sys.argv:
    from pathlib import Path
    assert '--max-games=46' in sys.argv
    out = Path(next(x[6:] for x in sys.argv if x.startswith('--out=')))
    out.mkdir(parents=True)
    (out / 'generated').touch()
    import os, subprocess, time, signal
    mode = os.environ.get("SIMULATE")
    if mode:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        (out / 'pid').write_text(str(child.pid))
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
import subprocess, plistlib, os
original = subprocess.check_output
def hardware(cmd, **kwargs):
    if cmd[0] == "/usr/sbin/ioreg":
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
    assert (root / "0/generated").exists()
    output.mkdir()
    plan = json.loads(training_plan.read_bytes())
    receipt = dict(experiment_id=plan["record"]["experiment_id"], ancestry=[],
                   code_revision=plan["record"]["frozen_conditions"]["code_revision"],
                   plan_sha256=hashlib.sha256(training_plan.read_bytes()).hexdigest())
    games = [dict(scenario_id=str(i), labeled=True) for i in range(46)]
    result = dict(games_requested=46, games_failed=0, games_labeled=46, trace_count=46,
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

    def command(self, *args, simulate=""):
        result = subprocess.run(["scripts/ai", "train-local", "value", self.private, "--attempt", "trial", *args],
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
