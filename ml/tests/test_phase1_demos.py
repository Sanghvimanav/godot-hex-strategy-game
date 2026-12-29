"""Private demonstration import contract exercised with synthetic Arena sessions."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hex-strategy-game/tools"))

import phase1_demos as demos
from tactical_six import DEPLOYMENTS, initial_from_cells


class PracticeImport(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.manifest = dict(practice={}, independent=[])

    def session(self, name, side="terran", *, designated=True, seed=1701, deployment=1):
        state = initial_from_cells(DEPLOYMENTS[deployment])
        state["arena_metadata"] = dict(scenario_seed=seed)
        actors = next(g["units"] for g in state["groups"] if g["name"] == side)
        orders = [dict(unit_id=u["unit_id"], end_point=u["cell"], path=[],
                       action_key="reload" if u["unit_id"] in (3, 4, 5) else "rest_no_energy")
                  for u in actors]
        turn = dict(turn=1, state_before=state, state_after=state,
                    human_actions=orders, ai_actions=["secret"])
        path = self.root / name
        path.write_text(json.dumps(dict(game_id=name, human_group=side, turns=[turn], winner="secret")))
        if designated:
            self.manifest["practice"][sha256(path.read_bytes()).hexdigest()] = seed
        return path

    def test_only_designated_practice_reaches_projection(self):
        practice = self.session("practice")
        paths = [self.session("creator", designated=False), practice, practice,
                 self.session(demos.TUTORIAL)]
        games, sources, labels, families = demos.prepare(paths, self.manifest)
        self.assertEqual(len(games), 1)
        self.assertEqual(len(sources), 1)
        self.assertEqual(len(labels), 1)
        self.assertNotIn("secret", json.dumps(games))
        practice.write_text("{}")
        with self.assertRaisesRegex(ValueError, "missing"):
            demos.prepare(paths, self.manifest)

    def test_sampling_requires_one_seed_per_geometry_and_one_geometry_per_seed(self):
        original = self.session("first")
        for seed, deployment in [(1702, 1), (1701, 2)]:
            alias = self.session("alias", seed=seed, deployment=deployment)
            with self.assertRaisesRegex(ValueError, "family"):
                demos.prepare([original, alias], self.manifest)
            del self.manifest["practice"][sha256(alias.read_bytes()).hexdigest()]

    def test_original_snapshot_can_be_audited_without_backfilling_family_tags(self):
        from phase1_human_fit import practice_rows
        path = self.session("original")
        sources = self.manifest["practice"]
        row = dict(trace=next(iter(sources)), seed=1701)
        snapshot = self.root / "legacy.json"
        frozen = json.dumps(dict(sources=sources, rows={"one": row})).encode()
        snapshot.write_bytes(frozen)
        plan = dict(human_sha256=sha256(frozen).hexdigest(), human_sources=sources, holdout=[])
        self.assertEqual(practice_rows(snapshot, plan, [path]), [row])
        self.assertEqual(snapshot.read_bytes(), frozen)

    def test_rotated_faction_swap_cannot_be_independent_even_with_a_new_seed(self):
        path = self.session("practice")
        reused = initial_from_cells(DEPLOYMENTS[1])
        reused["arena_metadata"] = dict(scenario_seed=999)
        reused["groups"].reverse()
        for group in reused["groups"]:
            for unit in group["units"]:
                q, r = unit["cell"]
                unit["cell"] = [float(q+r), float(-q)]
        self.manifest["independent"] = [reused]
        with self.assertRaisesRegex(ValueError, "overlap"):
            demos.prepare([path], self.manifest)

    @unittest.skipUnless(os.environ.get("GODOT"), "requires imported Godot project")
    def test_repeat_and_extend_a_private_snapshot(self):
        paths = [self.session("first"), self.session("duplicate")]
        original = self.root / "original.json"
        demos.main(original, self.manifest, paths)
        frozen = original.read_bytes()
        self.assertEqual(original.stat().st_mode & 0o077, 0)
        self.assertNotIn(b"secret", frozen)
        self.assertEqual(json.loads(frozen)["rejected"], {"duplicate": 1})
        repeat = self.root / "repeat.json"
        demos.main(repeat, self.manifest, paths[::-1])
        self.assertEqual(repeat.read_bytes(), frozen)
        paths.append(self.session("new", "zerg"))
        extended = self.root / "extended.json"
        demos.main(extended, self.manifest, paths)
        data = json.loads(extended.read_bytes())
        self.assertEqual(len(data["sources"]), 3)
        self.assertEqual(len(data["families"]), 1)
        self.assertEqual({r["family"] for r in data["rows"].values()}, set(data["families"]))
        self.assertEqual({r["state"]["observer_group"] for r in data["rows"].values()}, {"terran", "zerg"})
        with self.assertRaises(FileExistsError):
            demos.main(original, self.manifest, paths)
        self.assertEqual(original.read_bytes(), frozen)
