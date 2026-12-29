"""Compact comparison fields for a verified local Experiment record."""
from datetime import date
import hashlib
import json
import math
import re


def number(value):
    return type(value) is int and value >= 0 or type(value) is float and math.isfinite(value) and value >= 0


def text(value):
    return value if isinstance(value, str) and value.strip() else None


def fingerprint(value):
    if value is not None:
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def configuration(frozen, model):
    config = {k: text(model.get(k)) for k in ("family", "design_parent", "objective", "dataset", "split",
                                             "optimizer", "schedule", "search", "runtime")}
    for key in ("parameters", "history"):
        if type(model.get(key)) is int and model[key] >= 0:
            config[key] = model[key]
    features = model.get("features")
    if isinstance(features, list) and all(map(text, features)):
        config["features"] = features
    parent = model.get("weight_parent")
    if "weight_parent" in model and parent is None:
        config["weight_parent"] = "Fresh start"
    elif isinstance(parent, str) and re.fullmatch("[a-f0-9]{64}", parent):
        config["weight_parent"] = parent
    execution = frozen["execution"]
    config.update(code_revision=frozen["code_revision"], rules_version=frozen["rules_version"],
                  hardware=execution["hardware"], budget_ms=execution["decision_time_budget_ms"],
                  evaluator_sha256=fingerprint(frozen["handwritten_evaluator"]),
                  seeds_sha256=fingerprint(frozen.get("seeds")), fixture=frozen["fixture_or_seed_source"])
    return config


def decisions(rows):
    statuses = ("Proposed", "Ready", "Running", "Successful", "Negative", "Inconclusive", "Deferred", "Superseded")
    history = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("status") not in statuses:
            continue
        try:
            when = date.fromisoformat(row["date"])
        except (KeyError, TypeError, ValueError):
            continue
        if text(row.get("reason")) and text(row.get("next_action")):
            history.append(dict(date=when.isoformat(), status=row["status"], reason=row["reason"],
                                next_action=row["next_action"]))
    return sorted(history, key=lambda row: row["date"])


def aggregates(values):
    if isinstance(values, dict):
        return {k: v for k, v in values.items() if re.fullmatch("[a-z][a-z0-9_]*", k) and number(v)}


def report(record, data):
    frozen = record["frozen_conditions"]
    model = frozen.get("representation")
    if not isinstance(model, dict) or not re.fullmatch("[A-Z][0-9]{2}", text(model.get("question_id")) or ""):
        return None
    config = configuration(frozen, model)
    config.update(sources_sha256=fingerprint(record["data_sources"]), phase=frozen["phase"])
    result = dict(question_id=model["question_id"], config=config,
                  record_status=record["status"], schema=record["record_schema_version"],
                  history=decisions(record.get("question_history")), quality=record["evidence_quality"],
                  hypothesis=record["hypothesis"], change=record["controlled_change"],
                  interpretation=record["interpretation"], next_decision=record["next_decision"],
                  tactics=aggregates(data.get("tactics")), latency_ms=aggregates(data.get("latency_ms")))
    interval = data.get("interval")
    if isinstance(interval, list) and len(interval) == 2 and all(map(number, interval)) and interval[0] <= interval[1] <= 1:
        result["interval"] = interval
    curve = data.get("curve")
    if isinstance(curve, list) and all(isinstance(p, dict) and type(p.get("epoch")) is int
                                       and p["epoch"] >= 0 and number(p.get("loss")) for p in curve):
        result["curve"] = [dict(epoch=p["epoch"], loss=p["loss"]) for p in curve]
    if type(data.get("distinct_rows")) is int and data["distinct_rows"] >= 0:
        result["distinct_rows"] = data["distinct_rows"]
    return result
