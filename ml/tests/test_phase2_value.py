"""Small synthetic labels and public Godot observation probes only."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

PROJECT = Path(__file__).resolve().parents[2] / "hex-strategy-game"
sys.path.insert(0, str(PROJECT / "tools"))
from tactical_openings import opening
from tactical_reservations import reserve_openings


def pair(seed, winner="zerg", reason="elimination", turns=1):
    initial = opening(seed)["initial"]
    request = dict(seed=seed, arm="reference", cells=[u["cell"] for u in initial["groups"][0]["units"]])
    history = []
    for turn in range(1, turns+1):
        event = dict(after="board")
        for group in initial["groups"]:
            side = group["name"]
            view = dict(initial, observer_group=side, last_seen={}, turn_number=turn)
            legal = [dict(unit_id=u["unit_id"], action_key="rest", path=[], end_point=u["cell"])
                     for u in group["units"]]
            cap = dict(actions=dict(rest=dict(key="rest")), sight_range=12)
            inputs = dict(legal_actions=legal, capabilities={str(i): cap for i in range(1, 7)})
            event[side] = dict(state=view, inputs=inputs, target=legal, played=legal, simulations=1)
        history.append(event)
    outcome = dict(winner=winner, draw=not winner and reason != "turn_limit", termination_reason=reason)
    trace = dict(initial=initial, request=request, history=history, termination=reason, outcome=outcome)
    return trace, deepcopy(trace)


class ValueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pools = {name: [opening(seed)["initial"]] for name, seed in
                 zip(("development", "diagnostic", "selection", "v22"), range(20011, 20015))}
        pools["training"] = [opening(i)["initial"] for i in range(10201, 10207)]
        cls.reservation = reserve_openings(pools, dict(rehearsal=[], calibration=[], comparison=[], reserved=[]))

    def test_only_replayed_reference_games_in_separate_training_families(self):
        from phase2_data import verified
        train, held = pair(10202), pair(10201)
        self.assertEqual(verified([train], [held], self.reservation), ([train[0]], [held[0]]))
        tampered = deepcopy(train)
        tampered[1]["outcome"]["winner"] = "terran"
        illegal = deepcopy(train)
        for trace in illegal:
            trace["history"][0]["zerg"]["played"] = []
        for invalid in (tampered, illegal, pair(10203), pair(20011), held):
            with self.assertRaises(ValueError):
                verified([invalid], [held], self.reservation)
