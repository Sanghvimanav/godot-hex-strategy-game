"""Synthetic C0 actor scores, no private evidence required."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))

import spatial_policy as sp
from phase1_score import score


def example(side, choices):
    units = [dict(unit_id=i, cell=[i, 0], health=3, energy=1) for i in range(len(choices))]
    state = dict(observer_group=side, hex_radius=2, last_seen={},
                 groups=[dict(name=s, units=units if s == side else []) for s in ("terran", "zerg")],
                 command_hexes=dict(terran=[2, 0], zerg=[-2, 0]))
    actions, selected = [], []
    for i, n in enumerate(choices):
        actions.extend(dict(unit_id=i, action_key="shot", end_point=[0, y], path=[])
                       for y in (-1, 1)[:n])
        selected.append(actions[-1])
    cap = dict(sight_range=2, actions={"shot": dict(key="shot", type="ability", max_range=2)})
    inputs = dict(capabilities={str(i): cap for i in range(len(units))}, legal_actions=actions)
    return dict(state=state, inputs=inputs, turn=1,
                labels=dict(proposal=dict(plans=[dict(actions=selected)], selected_rank=0)))


class Scores(unittest.TestCase):
    def test_uniform_model_weights_each_actor_once_across_factions(self):
        net = sp._model(225, True)
        net.load_state_dict({k: v.zero_() for k, v in net.state_dict().items()})
        result = score(net, [example("terran", [1, 1]), example("zerg", [2]), example("zerg", [])])
        self.assertEqual(result["terran"]["correct"], 2)
        self.assertEqual(result["zerg"]["actors"], 1)
        self.assertAlmostEqual(result["zerg"]["loss"], math.log(2))
        self.assertAlmostEqual(result["all"]["accuracy"], 2 / 3)
        self.assertAlmostEqual(result["all"]["loss"], math.log(2) / 3)

    def test_mismatched_checkpoint_is_rejected_before_loading(self):
        from tempfile import TemporaryDirectory
        from phase1_score import load_model

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "e02sgd.pt").write_bytes(b"altered")
            (root / "exp-phase1-e02sgd-84feb55-receipt.json").write_text(
                '{"checkpoint":"wrong","failed":false}')
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                load_model(root, "e02sgd")

    def test_changed_corpus_is_rejected_before_scoring(self):
        from tempfile import TemporaryDirectory
        from phase1_score import load_split

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "corpus.json").write_text('{"manifest":{},"examples":{}}')
            (root / "e02adam-predeclared.json").write_text(
                '{"frozen_conditions":{"corpus_sha256":"wrong"}}')
            with self.assertRaisesRegex(ValueError, "corpus"):
                load_split(root)

    def test_incomplete_record_cannot_support_a_report(self):
        from tempfile import TemporaryDirectory
        from phase1_score import report

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "records").mkdir()
            (root / "records/exp-phase1-e02adam-84feb55.json").write_text('{"status":"planned"}')
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(root, root, "e02adam")
