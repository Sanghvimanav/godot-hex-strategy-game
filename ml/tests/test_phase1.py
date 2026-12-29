import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))

from phase1_demos import canonical, collect
from phase1_fit import team


class Demonstrations(unittest.TestCase):
    def test_training_rejects_missing_or_aliased_family_provenance(self):
        from phase1_fit import fit
        from ml.tests.test_phase1_score import example

        row = example("terran", [2])
        first = dict(row, seed=1, family="a"*64)
        for alias in (dict(row, seed=2), dict(first, seed=2), dict(first, family="b"*64)):
            with self.assertRaisesRegex(ValueError, "family"):
                fit([row], [], lambda: None, steps=0, optimizer="SGD", rate=.1, demos=[first, alias])

    def test_only_known_attack_paths_can_be_normalized(self):
        for key in ("attack_ray", "attack_hydralisk", "move_short", "fast_move"):
            recorded = dict(action_key=key, unit_id=3, path=[[1, 0]], end_point=[2, 0])
            current = dict(recorded, path=[])
            self.assertEqual(canonical(recorded, [current]), current if key.startswith("attack") else recorded)
            self.assertEqual(canonical(recorded, [dict(current, end_point=[1, 0])]), recorded)

    @patch("phase1_demos.encode")
    def test_private_rows_drop_duplicates_and_reject_illegal_labels(self, encode):
        order = dict(unit_id=1, path=[], end_point=[1, 1], action_key="reload")
        labels = {("a", 1): [order], ("b", 1): [order], ("c", 1): [dict(order, unit_id=2)],
                  ("d", 1): [dict(order, end_point=[3, 3])]}
        views = [dict(id=k, turn=1, inputs=dict(legal_actions=[order]), state={}) for k in "abcd"]
        result = collect(views, labels, dict.fromkeys("abcd", 1701))
        self.assertEqual(result["rejected"], dict(duplicate=1, incomplete_or_empty=1, illegal=1))
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(team(next(iter(result["rows"].values()))), [order])
        encode.assert_called_with({}, dict(legal_actions=[order]), 1)


class ConditionalLoss(unittest.TestCase):
    def test_actor_weight_and_rotation_keep_reference_labels(self):
        import spatial_policy as sp
        from phase1_fit import prepare, measure

        units = [dict(unit_id=i, cell=[i, 0], health=3, energy=1) for i in (0, 1)]
        state = dict(observer_group="terran", hex_radius=2, last_seen={},
                     groups=[dict(name="terran", units=units), dict(name="zerg", units=[])],
                     command_hexes=dict(terran=[2, 0], zerg=[-2, 0]))
        actions = [dict(unit_id=i, action_key="shot", end_point=[0, y], path=[])
                   for i in (0, 1) for y in (-1, 1)]
        cap = dict(sight_range=2, actions={"shot": dict(key="shot", type="ability", max_range=2)})
        inputs = dict(capabilities={"0": cap, "1": cap}, legal_actions=actions)
        selected = [actions[1], actions[2]]
        row = dict(state=state, inputs=inputs, turn=1,
                   labels=dict(proposal=dict(plans=[dict(actions=selected)], selected_rank=0)))
        net = sp._model(225, True)
        loss, _, count = measure(net, [prepare(row, 0)])
        self.assertEqual(count, 2)
        self.assertAlmostEqual(loss.item() * count, sp._loss(net, row).item())
        for k in range(6):
            board, tasks = prepare(row, k)
            self.assertEqual([task.others for task in tasks], [[2], [1]])
            self.assertEqual([board.order(opts[label]) for opts, _, label in tasks], selected)

    def test_scaling_logs_each_faction_and_worker_time(self):
        from phase1_fit import fit
        units = [dict(unit_id=0, cell=[0, 0], health=3, energy=1)]
        actions = [dict(unit_id=0, action_key="shot", end_point=[0, y], path=[]) for y in (-1, 1)]
        cap = dict(sight_range=2, actions={"shot": dict(key="shot", type="ability", max_range=2)})
        inputs = dict(capabilities={"0": cap}, legal_actions=actions)
        rows = []
        for side in ("terran", "zerg"):
            state = dict(observer_group=side, hex_radius=2, last_seen={},
                         groups=[dict(name=s, units=units if side == s else []) for s in ("terran", "zerg")],
                         command_hexes=dict(terran=[2, 0], zerg=[-2, 0]))
            rows.append(dict(state=state, inputs=inputs, turn=1,
                             labels=dict(proposal=dict(plans=[dict(actions=actions[:1])], selected_rank=0))))
        curve, _ = fit(rows * 8, rows, lambda: None, steps=1, optimizer="SGD", rate=.1, scaling=True)
        self.assertGreater(curve["1"]["seconds"], curve["0"]["seconds"])
        for point in curve.values():
            self.assertEqual(point["held"]["actors"], 2)
            self.assertEqual(point["factions"]["terran"]["actors"], 1)
            self.assertEqual(point["factions"]["zerg"]["actors"], 1)
