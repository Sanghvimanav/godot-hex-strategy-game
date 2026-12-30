"""Opt-in matched Sentinel proposal ablation. Dispatch and accounting belong to the operator."""
import hashlib
import json
import math
import tempfile
import time
from pathlib import Path

from proposal_budget import Deadline
from economy_transfer import _invoke
from full_game_dev import digest
from handwritten_arena import PROJECT
from tactical_attempt import file_hash, read_attempt, run_attempt
import tactical_calibration as calibration
import phase2_comparison
from sentinel_screen import roster
from tactical_openings import TacticalPairs, reserve
from tactical_reservations import reserve_openings


class _Comparison(TacticalPairs):
    profiles = ("vanguard_sentinel", "learned")
    identity = dict(TacticalPairs.identity, map_profile="proposal_comparison_v1")
    fixture_identity = dict(identity, map_profile="proposal_comparison_fixture")

    def __init__(self, checkpoint, *, control=None, value=None, ablation=None, reply=None):
        self.extra = {} if control is None else dict(control=control)
        if ablation is not None:
            if ablation not in ("A", "B", "C", "D", "E", "F", "G") or (value is None) != (ablation == "A"):
                raise ValueError("unexpected ablation model selection")
            if not control or checkpoint["sha256"] == control["sha256"]:
                raise ValueError("ablation requires a distinct control policy")
            self.extra["ablation"] = ablation
        if value is not None:
            if ablation is None and control != checkpoint:
                raise ValueError("value comparison requires the same policy")
            model = json.loads(Path(value["path"]).read_bytes())
            if ablation in ("C", "D", "E", "F", "G"):
                policy = json.loads(Path(checkpoint["path"]).read_bytes())
                expected = "c0_spatial_value_v1" if ablation in ("E", "F") else "c0_position_value_v1"
                if ablation == "G":
                    expected = "c0_map_value_v1"
                if model["format"] != expected or model.get("policy_sha256") != digest(policy):
                    raise ValueError("neural value does not match the proposal policy")
                if ablation in ("E", "F", "G"):
                    from c0_value import valid, SOURCE
                    if (not valid(model) or any(policy.get(k) != v for k, v in SOURCE.items())
                            or any(policy["weights"].get(k) != v for k, v in model["spatial"].items())
                            or any(policy["weights"].get("project."+k) != v for k, v in model["project"].items())):
                        raise ValueError("value encoder differs from frozen C0")
            elif model["format"] != "tactical_position_value_v1":
                raise ValueError("expected logistic value checkpoint")
            self.extra["value"] = value
        if ablation == "F" and reply != {k: checkpoint[k] for k in ("path", "sha256")}:
            raise ValueError("shared reply must use the challenger policy")
        if (reply is not None) != (ablation in ("D", "F")):
            raise ValueError("reply checkpoint required exclusively for D and F")
        if ablation == "D" and json.loads(Path(reply["path"]).read_bytes()).get("format") != "c0_reply_v1":
            raise ValueError("D requires a dedicated reply checkpoint")
        if reply is not None:
            self.extra["reply"] = reply
        self.checkpoint = checkpoint

    @classmethod
    def from_plan(cls, plan):
        return cls(plan["checkpoint"], control=plan.get("control"), value=plan.get("value"),
                   ablation=plan.get("ablation"), reply=plan.get("reply"))

    def _case(self, seed):
        return reserve([], [seed])[0]

    def _request(self, seed):
        self._case(seed)
        return dict(super()._request(seed), checkpoint=self.checkpoint, **self.extra)

    def _roster(self):
        control = roster()["terran"]["vanguard_sentinel"]
        learned = dict(control, settings=dict(control["settings"], proposal_checkpoint=self.checkpoint))
        if "ablation" in self.extra:
            learned["ablation"] = self.extra["ablation"]
        if "value" in self.extra:
            learned["settings"]["value_checkpoint"] = self.extra["value"]
        if "reply" in self.extra:
            learned["settings"]["reply_checkpoint"] = self.extra["reply"]
        if self.extra:
            control = dict(control, settings=dict(control["settings"], proposal_checkpoint=self.extra["control"]))
        return dict(vanguard_sentinel=control, learned=learned)


def _allocation(seeds, pool, pools, history):
    if pool not in ("development", "diagnostic", "selection"):
        raise ValueError("expected a V2.2A comparison pool")
    if not isinstance(history, dict) or "practice" not in history:
        raise ValueError("declare all practice ancestry before comparison")
    reservation = reserve_openings(pools, history)
    for case in reserve([], seeds):
        reservation.require(pool, case["initial"])
    return dict(pool=pool, reservation_sha256=digest([pools, history]))


def preflight(godot, seeds, seconds_cap, checkpoint, *, control=None, value=None, ablation=None, reply=None,
              pool=None, pools=None, history=None):
    seeds = list(seeds)
    allocation = _allocation(seeds, pool, pools, history)
    conditions = _conditions(godot, seeds, seconds_cap, checkpoint, control=control, value=value,
                             ablation=ablation, reply=reply)
    return dict(conditions, **allocation)


def _conditions(godot, seeds, seconds_cap, checkpoint, *, control, value, ablation, reply):
    checkpoint = _resolve_checkpoint(godot, checkpoint)
    suite = _Comparison(
        checkpoint,
        control=_resolve_checkpoint(godot, control) if control is not None else None,
        value=_resolve_checkpoint(godot, value, kind="value") if value is not None else None,
        ablation=ablation,
        reply=_resolve_checkpoint(godot, reply, kind="reply") if reply is not None else None,
    )
    if ablation in ("C", "D"):
        from phase2_abcd import verify_projection
        verify_projection(json.loads(Path(checkpoint["path"]).read_bytes()),
                          json.loads(Path(value["path"]).read_bytes()))
    plan = calibration.preflight(godot, seeds, seconds_cap)
    return dict(plan, purpose="proposal_comparison", checkpoint=checkpoint, roster=suite._roster(),
                suite=suite.identity, timing=("wall seconds including replay" if control is not None else
                                             "wall seconds including matched control searches and replay"),
                **suite.extra)


def _resolve_checkpoint(godot, checkpoint, *, budget=None, kind="checkpoint"):
    if not isinstance(checkpoint, dict) or not isinstance(checkpoint.get("path"), str):
        raise ValueError("missing retained checkpoint")
    if kind != "checkpoint" and set(checkpoint) != {"path", "sha256"}:
        raise ValueError(f"invalid {kind} checkpoint descriptor")
    path = Path(checkpoint["path"])
    if (not path.is_absolute() or not path.is_file() or path.stat().st_size > 1048576
            or path.resolve().is_relative_to(PROJECT.parent) or file_hash(path) != checkpoint.get("sha256")):
        raise ValueError("expected retained checkpoint and matching digest")
    # Validate with the same CPU loader as the picker before admitting any game.
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        with (folder / "identity.log.txt").open("x") as log:
            try:
                deadline = min(time.monotonic() + 10, budget.end) if budget else time.monotonic() + 10
                return _invoke(folder, godot, deadline, log, "identity",
                               map_profile=_Comparison.identity["map_profile"],
                               **{kind: checkpoint})
            except ValueError as error:
                label = "proposal" if kind == "checkpoint" else kind
                raise ValueError(f"incompatible {label} checkpoint") from error


def _check(plan, godot):
    # Historical evidence predates allocation binding. Recheck the original
    # runtime conditions for replay without admitting a new dispatch.
    conditions = _conditions(godot, plan["seeds"], plan["seconds_cap"], plan["checkpoint"],
                             control=plan.get("control"), value=plan.get("value"),
                             ablation=plan.get("ablation"), reply=plan.get("reply"))
    if "reservation_sha256" in plan:
        conditions.update(pool=plan["pool"], reservation_sha256=plan["reservation_sha256"])
    if digest(conditions) != digest(plan):
        raise ValueError("comparison conditions changed")


def run_pair(plan, seed, folder, godot, remaining_seconds, *, authorized=False,
             pool=None, pools=None, history=None):
    if authorized is not True:
        raise PermissionError("separate activation and operator admission required")
    allocation = _allocation(plan["seeds"], pool, pools, history)
    if any(plan.get(k) != v for k, v in allocation.items()):
        raise ValueError("comparison reservation changed")
    return _run(plan, seed, folder, godot, remaining_seconds, fixture=False)


def rehearse(folder, godot, checkpoint, *, budget=None, control=None, value=None, ablation=None, reply=None):
    budget = budget or Deadline(45)
    budget.remaining()
    checkpoint = _resolve_checkpoint(godot, checkpoint, budget=budget)
    if control is not None:
        control = _resolve_checkpoint(godot, control, budget=budget)
    if value is not None:
        value = _resolve_checkpoint(godot, value, budget=budget, kind="value")
    if reply is not None:
        reply = _resolve_checkpoint(godot, reply, budget=budget, kind="reply")
    suite = _Comparison(checkpoint, control=control, value=value, ablation=ablation, reply=reply)
    plan = dict(purpose="fixture", checkpoint=checkpoint, code_revision="fixture", seeds=[20001],
                suite=suite.fixture_identity, roster=suite._roster(), max_turns=1, seconds_cap=45, **suite.extra)
    return plan, _run(plan, 20001, folder, godot, min(45, budget.remaining()), fixture=True)


def _run(plan, seed, folder, godot, seconds, *, fixture):
    return run_attempt(plan, seed, folder, godot, seconds, fixture=fixture,
                       suite=_Comparison.from_plan(plan), check=_check)


def _read(plan, folder):
    attempt = read_attempt(plan, folder)
    if attempt["failure"]:
        return attempt, None
    raw = (folder / ("rehearse.json" if plan["purpose"] == "fixture" else "play.json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != attempt["source_sha256"]:
        raise ValueError("saved comparison changed")
    pair = json.loads(raw)
    expected = dict(suite=plan["suite"], roster=plan["roster"], cap=plan["max_turns"],
                    **reserve([], [attempt["seed"]])[0])
    if digest({k: v for k, v in pair.items() if k != "games"}) != digest(expected):
        raise ValueError("comparison differs from plan")
    return attempt, pair


def verify_pair(plan, folder, godot, remaining_seconds):
    deadline = time.monotonic() + remaining_seconds
    attempt, pair = _read(plan, folder)
    if pair is None:
        raise ValueError("failed comparison")
    fixture = plan["purpose"] == "fixture"
    if not fixture:
        _check(plan, godot)
    if "value" in plan:
        phase2_comparison.verify_value_samples(plan["value"], pair["games"])
    if "reply" in plan:
        if plan.get("ablation") == "F":
            from shared_reply import verify_samples
        else:
            from c0_reply import verify_samples
        verify_samples(plan["reply"], pair["games"])
    with (folder / "audit.log").open("a") as log:
        _Comparison.from_plan(plan).replay_saved(folder, godot, plan["code_revision"],
                                                 deadline-time.monotonic(), log, fixture=fixture)
    return attempt


def team_digest(actions):
    # Array order is incidental to a simultaneous submission.
    return digest(sorted(actions, key=lambda a: a["unit_id"]))


def _game(seed, game, side, timings, head_to_head):
    if game["challenger_group"] != side:
        raise ValueError("incorrect faction swap")
    other = game["champion_group"]
    row = dict(seed=seed, sentinel=side, winner=game["winner_group"], reason=game["termination_reason"],
               replacements=0, learned_selected=0)
    if not head_to_head:
        row.update(paired_decisions=len(game["history"]), candidate_changes=0, order_changes=0, first_change=None)
    for turn in game["history"]:
        timings["learned"].append(turn["decision_times_ms"][side])
        timings["control"].append(turn["decision_times_ms"][other])
        if head_to_head:
            model = turn["models"][side]
            row["replacements"] += model["replaced"]
            row["learned_selected"] += team_digest(turn[side + "_actions"]) == team_digest(model["actions"])
            continue
        timings["matched_control"].append(turn["control"]["elapsed_ms"])
        live = {team_digest(p["actions"]) for p in turn["proposals"][side]["plans"]}
        baseline = {team_digest(actions) for actions in turn["control"]["candidates"]}
        submitted = team_digest(turn[side + "_actions"])
        row["candidate_changes"] += live != baseline
        row["replacements"] += turn["learned"]["replaced"]
        row["learned_selected"] += submitted == team_digest(turn["learned"]["actions"])
        if submitted != team_digest(turn["control"]["actions"]):
            row["order_changes"] += 1
            if row["first_change"] is None:
                row["first_change"] = turn["turn"]
    return row


def _timing(samples):
    return dict(decisions=len(samples), total_ms=sum(samples), maximum_ms=max(samples, default=None),
                p95_ms=sorted(samples)[math.ceil(.95 * len(samples))-1] if samples else None)


def report(plan, folders):
    pending = set(plan["seeds"])
    failures, games = {}, []
    head_to_head = "control" in plan
    timings = dict(control=[], learned=[])
    metrics = ["replacements", "learned_selected"]
    if not head_to_head:
        timings["matched_control"] = []
        metrics.extend(("paired_decisions", "candidate_changes", "order_changes"))
    elapsed = 0
    for folder in folders:
        attempt, pair = _read(plan, folder)
        seed = attempt["seed"]
        seconds = attempt["elapsed_seconds"]
        if seed not in pending or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("duplicate pair or missing worker time")
        pending.remove(seed)
        elapsed += seconds
        if pair is None:
            failures[seed] = attempt["failure"]
        else:
            for game, side in zip(pair["games"], calibration.SIDES, strict=True):
                row = _game(seed, game, side, timings, head_to_head)
                if "value" in plan or "ablation" in plan:
                    row["command"] = phase2_comparison.commands(game["history"])
                games.append(row)
    counts = {key: sum(g[key] for g in games) for key in metrics}
    if plan["purpose"] == "fixture" or failures or pending or elapsed > plan["seconds_cap"]:
        verdict, why = "inconclusive", "Fixture, incomplete sample or exceeded allocation."
    elif head_to_head:
        verdict, why = "observed", "Head-to-head games recorded. Assess paired scores across initializations."
    elif counts["order_changes"]:
        verdict, why = "observed", "At least one matched search changed orders. Strength remains untested statistically."
    elif counts["candidate_changes"]:
        verdict, why = "negative", "Candidate sets changed but search selected the same orders throughout."
    else:
        verdict, why = "negative", "No distinct candidate set or selected orders on these observations."

    def scores(learned):
        result = calibration._scores(games, learned)
        if head_to_head:
            for row in result.values():
                row["resolved_only_score"] = row.pop("score")
        return result

    if "value" in plan:
        counts["value_sha256"] = plan["value"]["sha256"]
    if "reply" in plan:
        counts["reply_sha256"] = plan["reply"]["sha256"]
    if "ablation" in plan:
        counts.update(ablation=plan["ablation"], control_sha256=plan["control"]["sha256"])
    if "value" in plan or "ablation" in plan:
        counts["paired"] = phase2_comparison.paired(games)
    return dict(plan_sha256=digest(plan), checkpoint_sha256=plan["checkpoint"]["sha256"],
                game_charges=len(games)+2*len(failures), games=len(games), failures=failures,
                elapsed_seconds=elapsed, pending=sorted(pending), training_rows=0, incremental_usd=0,
                learned=scores(True), control=scores(False),
                timing={k: _timing(v) for k, v in timings.items()}, by_game=games,
                verdict=verdict, explanation=why, **counts)
