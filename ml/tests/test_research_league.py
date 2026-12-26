import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "hex-strategy-game/tools"
DOCS = ROOT / "docs/ai"
sys.path.insert(0, str(TOOLS))
import handwritten_arena as arena


def screen(root):
    plan = json.loads((DOCS / "t06-plan.json").read_text())
    manifest = json.loads((DOCS / "t06/exp-t06-handwritten/manifest.json").read_text())
    plan.update(experiment_id="exp-example", record_states=True)
    folder = root / plan["experiment_id"]
    folder.mkdir()
    (root / "records").mkdir()
    traces = []
    for game in manifest["games"]:
        history = []
        for i in range(game["turns_played"]):
            turn = dict(terran_actions=[], zerg_actions=[], state_before={"turn": i})
            for role in arena.ROLES:
                side = game[role + "_group"]
                turn[side + "_search_simulations"] = game[role + "_search"]["simulations"] if i == 0 else 0
            history.append(turn)
        traces.append(dict(game_id=game["game_id"], pair_id=game["pair_id"], history=history,
                           winner_agent=game["winner_agent"], decision_times_ms=[dict(terran=1, zerg=1)] * len(history)))
    record = arena.complete(arena.freeze(plan, manifest["code_revision"]), manifest, traces)
    (folder / "plan.json").write_text(json.dumps(plan))
    (folder / "manifest.json").write_text(json.dumps(manifest))
    (folder / "traces.jsonl").write_text("".join(json.dumps(t) + "\n" for t in traces))
    (root / "records/exp-example.json").write_text(json.dumps(record))
    return folder


class ResearchLeagueTest(unittest.TestCase):
    def test_screen_checks_start_states_even_when_totals_match(self):
        from research_evidence import load_screen
        with tempfile.TemporaryDirectory() as tmp:
            folder = screen(Path(tmp))
            record, manifest, traces = load_screen(folder)
            self.assertEqual(record["experiment_id"], "exp-example")
            self.assertEqual(manifest["games"][0]["winner_agent"], "draw")
            traces[0]["history"][0]["state_before"]["turn"] += 1
            (folder / "traces.jsonl").write_text("".join(json.dumps(t) + "\n" for t in traces))
            with self.assertRaisesRegex(ValueError, "Unmatched starts"):
                load_screen(folder)
