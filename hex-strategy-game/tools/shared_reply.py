"""Independently score F's recorded enemy candidates from the challenger observation."""
import math

import torch

from c0_reply import _empty_reply
from proposal_model import distance
import spatial_policy as sp


def _proxy(view, capabilities):
    # The opposing side can only use actors present in our observation.
    own, enemy = sorted(view["groups"], key=lambda g: g["name"] != view["observer_group"])
    sources = [(u["cell"], capabilities[str(u["unit_id"])]["sight_range"]) for u in enemy["units"]]
    visible = [u for u in own["units"] if not any(r > 0 for _, r in sources) or any(
        r > 0 and distance(u["cell"], p) <= r for p, r in sources)]
    return dict(observer_group=enemy["name"], groups=[enemy, dict(own, units=visible, resources={})],
                last_seen={}, tile_resources={}, command_hexes=view["command_hexes"], hex_radius=view["hex_radius"])


@torch.no_grad()
def verify_samples(descriptor, games):
    _, net = sp._load(descriptor)
    for game in games:
        side = game["challenger_group"]
        for turn in game["history"]:
            trace = turn["reply"]
            view = turn["views"][side]
            if trace["sha256"] != descriptor["sha256"] or trace["sha256"] != turn["models"][side]["sha256"]:
                raise ValueError("reply did not use challenger weights")
            if trace["evaluations"] == 0 and _empty_reply(view, trace):
                continue
            caps = turn["inputs"][side]["capabilities"]
            state = _proxy(view, caps)
            plans, scores = trace["sample"]["plans"], trace["sample"]["scores"]
            orders = [a for plan in plans for a in plan]
            if not (len(orders) == trace["evaluations"] > 0 and
                    len(plans) == len(scores) == trace["pool_size"] >= trace["width"] > 0):
                raise ValueError("invalid shared policy trace")
            inputs = dict(legal_actions=orders, capabilities={str(u["unit_id"]): caps[str(u["unit_id"])]
                          for group in state["groups"] for u in group["units"]})
            embeddings = net.embed(sp.encode(state, inputs, turn["turn"]))
            start = 0
            for plan, score in zip(plans, scores, strict=True):
                end = start + len(plan)
                if not plan or len(set(a["unit_id"] for a in plan)) != len(plan):
                    raise ValueError("invalid actor selection")
                team = embeddings[start:end]
                predicted = net.head(torch.cat((team, team.sum(0)-team), 1)).sum().item()
                if not math.isclose(predicted, score, rel_tol=1e-6, abs_tol=1e-6):
                    raise ValueError("shared reply differs from Python")
                start = end
            if trace["selected"] != sorted(range(len(scores)), key=lambda i: -scores[i])[:trace["width"]]:
                raise ValueError("incorrect reply ranking")
