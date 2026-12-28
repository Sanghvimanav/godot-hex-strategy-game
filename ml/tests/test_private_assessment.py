import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ml.private_assessment import assessment, destination, persist


class PrivateAssessmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.mount = base / "external"
        self.mount.mkdir(mode=0o700)
        self.private = base / "private"
        self.work = self.private / "work"
        self.work.mkdir(parents=True)
        self.checkout = base / "checkout"
        self.checkout.mkdir(mode=0o700)

    def test_private_mount_required_before_generation(self):
        with self.assertRaises(ValueError):
            destination(self.mount, self.private, self.checkout)
        with patch.object(Path, "is_mount", return_value=True):
            link = self.mount.with_name("alias")
            link.symlink_to(self.mount)
            for path in (link, self.checkout, self.work):
                path.chmod(0o700)
                with self.assertRaises(ValueError):
                    destination(path, self.private, self.checkout)
            self.mount.chmod(0o755)
            with self.assertRaises(ValueError):
                destination(self.mount, self.private, self.checkout)
            self.mount.chmod(0o700)
            target = destination(self.mount, self.private, self.checkout)
            persist(target, None)
            self.assertEqual(list(self.mount.iterdir()), [])
            persist(target, {"attempt": 1})
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                destination(self.mount, self.private, self.checkout)
            with self.assertRaises(FileExistsError):
                persist(target, {"attempt": 2})
            self.assertEqual(json.loads(target.read_bytes()), {"attempt": 1})

    def test_both_fresh_trainers_record_only_compact_diagnostics(self):
        for kind, dataset, checkpoint, ancestors, scores in [
            ("value", "self_play", "value_model.pt", [], dict(
                eval_nonterminal_examples=2, neural_eval_sign_accuracy_nonterminal=1.0,
                handwritten_eval_sign_accuracy_nonterminal=0.5)),
            ("ranked", "merged", "ranked.pt", ["c" * 64], dict(
                validation_ranking_pairs=1, eval_ranking_accuracy=1.0, eval_ranking_loss=0.03)),
        ]:
            folder = self.work / dataset
            folder.mkdir()
            receipt = dict(plan_sha256="a" * 64, code_revision="git:fixture", experiment_id="fixture",
                           ancestry=[dict(sha256=item, sources=["sensitive"]) for item in ancestors])
            (folder / "manifest.json").write_text(json.dumps(dict(training_export=receipt)))
            (self.work / checkpoint).write_bytes(b"synthetic")
            scores.update(validation_examples=3, eval_mse=0.2, validation_conflicting_input_groups=0)
            (self.work / "metrics.json").write_text(json.dumps(dict(scores, checkpoint="sensitive")))
            record = assessment(self.work, kind, 3)
            self.assertEqual(record["checkpoint_sha256"], hashlib.sha256(b"synthetic").hexdigest())
            self.assertEqual(record["plan_sha256"], receipt["plan_sha256"])
            self.assertEqual(record["generator_ancestry"], ancestors)
            self.assertIsNone(record["training_parent_sha256"])
            self.assertEqual(record["metrics"], scores)
            self.assertFalse(record["promotion_eligible"])
            self.assertEqual(record["retention_status"], "not_retained")
            self.assertNotIn("sensitive", json.dumps(record))
