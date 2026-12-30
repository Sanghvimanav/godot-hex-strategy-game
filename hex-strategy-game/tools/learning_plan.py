"""Resolve offline learning plans without opening data or starting workers."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re

from full_game_dev import digest

REGISTRY = Path(__file__).with_name("learning_registry.json")
C0 = dict(model="C0", dataset="E04-B", teacher="Sentinel-4x4", decisions=1000, held=44)
FIXED = dict(batch_size=16, distinct=True, rotate=False, demonstrations=False)
VARIABLE = {"steps", "rate", "seeds", "sampler_seed", "optimizer"}


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON key")
    return fields


def _validate(request, settings, control):
    if (not isinstance(request, dict)
            or set(request) != set(C0) | {"revision", "data_sha256", "split_sha256"}
            or digest({k: request[k] for k in C0}) != digest(C0)):
        raise ValueError("expected C0 E04-B fixed Sentinel split and identities")
    for field, size in (("revision", 40), ("data_sha256", 64), ("split_sha256", 64)):
        value = request[field]
        if not isinstance(value, str) or not re.fullmatch(f"[0-9a-f]{{{size}}}", value):
            raise ValueError(f"invalid {field}")
    if (type(control) is not int or control != 200 or not isinstance(settings, dict)
            or set(settings) != set(FIXED) | VARIABLE
            or digest({k: settings[k] for k in FIXED}) != digest(FIXED)):
        raise ValueError("incompatible C0 control, batching or augmentation")
    rate, steps = settings["rate"], settings["steps"]
    if (settings["optimizer"] not in ("SGD", "AdamW")
            or type(rate) not in (int, float) or not 0 < rate <= 1
            or type(steps) is not int or steps <= control):
        raise ValueError("invalid optimizer, rate (0,1] or steps (must exceed 200)")
    seeds = settings["seeds"]
    if (not isinstance(seeds, list) or not seeds
            or any(type(s) is not int or not 0 <= s < 2**63
                   for s in [settings["sampler_seed"], *seeds])
            or len(set(seeds)) != len(seeds)):
        raise ValueError("invalid or duplicate training seeds")


def resolve(request, *, version=None, overrides=None, registry=REGISTRY):
    catalog = json.loads(registry.read_text(), object_pairs_hook=unique_fields)
    mode = "pinned" if version is not None else "recommended"
    try:
        if version is None:
            version = catalog["recommended"]["C0"]
        recipe = catalog["recipes"][version]
        control = catalog["play_control_steps"]
        if (not isinstance(version, str) or not version or digest(recipe["compatibility"]) != digest(C0)
                or catalog["recommended"]["C0"] in catalog["experimental"]
                or not recipe["selection"] or not recipe["evidence"]):
            raise ValueError("ambiguous or incompatible C0 recipe")
        _validate(request, recipe["settings"], control)
    except (KeyError, TypeError) as error:
        raise ValueError("missing or invalid C0 recipe") from error
    overrides = {} if overrides is None else overrides
    if not isinstance(overrides, dict) or overrides.keys() - VARIABLE:
        raise ValueError("unsupported override")
    settings = recipe["settings"] | overrides
    _validate(request, settings, control)
    return _snapshot(request, version, mode, digest(recipe), settings, control, overrides)


def _snapshot(request, version, mode, recipe_sha256, settings, control, overrides):
    source = dict.fromkeys(settings, f"{mode}:{version}")
    source.update(dict.fromkeys(overrides, "override"))
    source.update(dict.fromkeys(request, "request"))
    source.update(control_steps="play_control", version=mode)
    body = dict(version=version, recipe_sha256=recipe_sha256, settings=settings,
                control_steps=control, request=request, overrides=overrides, source=source)
    return deepcopy(dict(body, content_sha256=digest(body)))


def verify_binding(plan, request, version):
    """Verify the original pin against its registered recipe even if the recommendation moved."""
    _verify(plan)
    pinned = resolve(request, version=version, overrides=plan["overrides"])
    mode = plan["source"]["version"]
    if mode not in ("recommended", "pinned"):
        raise ValueError("invalid version source")
    expected = _snapshot(request, version, mode, pinned["recipe_sha256"], pinned["settings"],
                         pinned["control_steps"], pinned["overrides"])
    if plan["content_sha256"] != expected["content_sha256"]:
        raise ValueError("incompatible learning snapshot")


def _verify(plan):
    if not isinstance(plan, dict):
        raise ValueError("expected plan object")
    body = plan.copy()
    if body.pop("content_sha256", None) != digest(body):
        raise ValueError("learning plan content digest mismatch")
    _validate(body["request"], body["settings"], body["control_steps"])


def save(plan, target):
    _verify(plan)
    with target.open("x") as stream:
        json.dump(plan, stream, indent=2, sort_keys=True)


def replay(target):
    """Restore without consulting today's recommendations."""
    plan = json.loads(target.read_text(), object_pairs_hook=unique_fields)
    _verify(plan)
    return plan


def c0_fits(plan):
    """Keyword arguments for phase1_fit.fit with the verified train and held splits."""
    _verify(plan)
    s = plan["settings"]
    return [dict(seed=seed, sampler_seed=s["sampler_seed"], optimizer=s["optimizer"],
                 rate=s["rate"], steps=s["steps"], rotate=s["rotate"], demos=(),
                 checkpoints=(plan["control_steps"], s["steps"]), scaling=True)
            for seed in s["seeds"]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--version")
    parser.add_argument("--overrides", default="{}")
    parser.add_argument("--snapshot", type=Path, help="create a new private plan file")
    args = parser.parse_args()
    try:
        plan = resolve(json.loads(args.request.read_text(), object_pairs_hook=unique_fields),
                       version=args.version, overrides=json.loads(args.overrides, object_pairs_hook=unique_fields))
        if args.snapshot:
            save(plan, args.snapshot)
        print(json.dumps(plan, indent=2, sort_keys=True))
    except (ValueError, OSError) as error:
        parser.error(str(error))
