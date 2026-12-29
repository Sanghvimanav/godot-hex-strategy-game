"""Private CPU C0 update boundaries for an already authorized caller."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import io
import os
from pathlib import Path
import random
import re
import tempfile

import torch

from full_game_dev import digest
import learning_plan
import phase1_fit
import spatial_policy


@dataclass(frozen=True)
class Checkpoint:
    path: Path
    sha256: str

    def read(self):
        data = self.path.read_bytes()
        if hashlib.sha256(data).hexdigest() != self.sha256:
            raise ValueError("checkpoint digest mismatch")
        return torch.load(io.BytesIO(data), map_location="cpu", weights_only=True)


@dataclass(frozen=True)
class WarmStart:
    checkpoint: Checkpoint
    run: str
    step: int
    changes: str

    def initialize(self, state):
        if (not self.run or state["run"] == self.run or type(self.step) is not int
                or self.step < 0 or not self.changes.strip()):
            raise ValueError("warm start requires new run, parent and changes")
        weights = self.checkpoint.read()
        if "plan" in weights:
            _validate_state(weights)
            if weights["run"] != self.run or weights["step"] != self.step:
                raise ValueError("wrong parent")
            weights = weights["weights"]
        try:
            _model(weights, state["seed"])
        except (TypeError, RuntimeError) as exc:
            raise ValueError("incompatible C0 weights") from exc
        state.update(weights=weights, parent=dict(run=self.run, step=self.step,
                     sha256=self.checkpoint.sha256, changes=self.changes))


def _publish(target, state):
    with tempfile.NamedTemporaryFile(dir=target.parent) as f:
        torch.save(state, f)
        f.flush()
        os.fsync(f.fileno())
        f.seek(0)
        receipt = Checkpoint(target, hashlib.file_digest(f, "sha256").hexdigest())
        os.link(f.name, target)
        return receipt


def _model(weights, seed):
    net = spatial_policy._model(seed, True)
    net.load_state_dict(weights, strict=True)
    for name, tensor in net.state_dict().items():
        if weights[name].dtype != tensor.dtype or not torch.isfinite(tensor).all():
            raise ValueError("invalid C0 weights")
    return net


def _validate_state(state):
    """Reject incomplete state before polling or performing any update."""
    try:
        if not isinstance(state["run"], str) or not re.fullmatch("[A-Za-z0-9_-]+", state["run"]):
            raise ValueError("invalid run")
        parent = state["parent"]
        if parent is not None and (not parent["run"] or parent["run"] == state["run"]
                                   or type(parent["step"]) is not int or parent["step"] < 0
                                   or not re.fullmatch("[a-f0-9]{64}", parent["sha256"])
                                   or not parent["changes"].strip()):
            raise ValueError("incomplete lineage")
        plan = state["plan"]
        seed, step = state["seed"], state["step"]
        configs = {fit["seed"]: fit for fit in learning_plan.c0_fits(plan)}
        config = configs[seed]
        if (type(step) is not int or not 0 < step <= config["steps"]
                or state["scheduler"] is not None or len(state["batches"]) != step):
            raise ValueError("invalid update boundary")
        sampler = random.Random(config["sampler_seed"])
        for batch in state["batches"]:
            if batch != sampler.sample(range(plan["request"]["decisions"]), 16):
                raise ValueError("invalid batch order")
        if sampler.getstate() != state["sampler_rng"]:
            raise ValueError("invalid sampler position")
        torch.Generator().set_state(state["torch_rng"])
        net = _model(state["weights"], seed)
        optimizer = getattr(torch.optim, config["optimizer"])(net.parameters(), lr=config["rate"])
        saved = state["optimizer"]
        if saved["param_groups"] != optimizer.state_dict()["param_groups"]:
            raise ValueError("incompatible optimizer")
        moments = saved["state"]
        if config["optimizer"] == "SGD":
            if moments != {}:
                raise ValueError("expected plain SGD")
        else:
            if set(moments) != set(range(len(list(net.parameters())))):
                raise ValueError("missing optimizer parameters")
            for i, parameter in enumerate(net.parameters()):
                if moments[i]["step"].item() != step:
                    raise ValueError("inconsistent optimizer step")
                for name in ("exp_avg", "exp_avg_sq"):
                    value = moments[i][name]
                    if (value.shape != parameter.shape or value.dtype != parameter.dtype
                            or not torch.isfinite(value).all()):
                        raise ValueError("invalid optimizer moments")
    except (AttributeError, KeyError, TypeError, RuntimeError, IndexError) as exc:
        raise ValueError("incomplete or incompatible C0 recovery") from exc


def fit_c0(rows, held, allocation, poll, *, plan, seed, root, run, until, resume=None,
           checkpoint=None, warm_start=None):
    """Advance one initialization to an absolute completed update."""
    configs = {fit["seed"]: fit for fit in learning_plan.c0_fits(plan)}
    request = plan["request"]
    if (len(rows) != request["decisions"] or len(held) != request["held"]
            or digest(rows) != request["data_sha256"]
            or digest([allocation, held]) != request["split_sha256"]):
        raise ValueError("training data or split mismatch")
    if not re.fullmatch("[A-Za-z0-9_-]+", run) or type(seed) is not int or seed not in configs:
        raise ValueError("invalid run or seed")
    config = configs[seed]
    state = (resume.read() if resume else
             dict(run=run, seed=seed, plan=deepcopy(plan), step=0, batches=[], scheduler=None, parent=None))
    if resume is not None and warm_start is not None:
        raise ValueError("choose resume or warm start")
    if resume:
        _validate_state(state)
    if warm_start:
        warm_start.initialize(state)
    if (state["run"] != run or state["seed"] != seed
            or state["plan"]["content_sha256"] != plan["content_sha256"]):
        raise ValueError("incompatible recovery")
    if type(until) is not int or not state["step"] < until <= config["steps"]:
        raise ValueError("invalid update boundary")
    folder = root / run
    target = folder / f"{until}.pt"
    if folder.is_symlink() or target.exists() or (not resume and folder.exists()):
        raise FileExistsError(target)
    config["steps"] = until
    with torch.random.fork_rng(devices=[]):
        phase1_fit.fit(rows, held, poll, **config, checkpoint=checkpoint, _recovery=state)
    folder.mkdir(mode=0o700, exist_ok=bool(resume))
    return _publish(target, state)


def cleanup_candidates(inventory, *, pinned, evidence):
    """Review only. An unreadable recovery might reference any ancestor, so abort."""
    protected = set(pinned) | set(evidence)
    latest = {}
    receipts = list(inventory)
    for receipt in receipts:
        state = receipt.read()
        _validate_state(state)
        if state["parent"]:
            protected.add(state["parent"]["sha256"])
        run = state["run"]
        if run not in latest or state["step"] > latest[run][0]:
            latest[run] = state["step"], receipt.sha256
    protected.update(sha for _, sha in latest.values())
    return [receipt for receipt in receipts if receipt.sha256 not in protected]
