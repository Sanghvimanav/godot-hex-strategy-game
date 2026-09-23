#!/usr/bin/env python3
"""Create, validate, and catalog versioned AI Experiment records.

This is deliberately a reporting boundary: Arena and training tools continue to
produce their existing raw artifacts. Later adapters can normalize those facts
into this contract without adding Experiment-record behavior to game runtime.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


RECORD_SCHEMA_VERSION = 1
CATALOG_SCHEMA_VERSION = 1
RECORD_STATUSES = {"planned", "in_progress", "completed", "invalidated"}
EVIDENCE_QUALITIES = {
    "not_yet_measured",
    "reproducible_raw_output",
    "recorded_summary",
    "code_history_inference",
}
GATE_STATES = {"not_assessed", "diagnostic_only", "eligible_pass", "eligible_fail"}
SOURCE_ROLES = {
    "self_play_training",
    "targeted_human_example",
    "familiar_evaluation",
    "unfamiliar_evaluation",
}
AUTHOR_TYPES = {"human", "agent"}
EXPERIMENT_ID_PATTERN = re.compile(r"^exp-[a-z0-9][a-z0-9-]*$")
AMENDMENT_ID_PATTERN = re.compile(r"^amd-[a-z0-9][a-z0-9-]*$")
TERMINAL_STATUSES = {"completed", "invalidated"}
ALLOWED_TRANSITIONS = {
    "planned": {"planned", "in_progress", "completed", "invalidated"},
    "in_progress": {"in_progress", "completed", "invalidated"},
}


class ValidationError(ValueError):
    """Raised when a record cannot enter the durable Experiment history."""


def _require_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    return value


def _require_mapping(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationError(f"{field} must be an object")
    return value


def _require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValidationError(f"{field} must be an array")
    return value


def _require_non_negative_number_or_null(value: Any, field: str) -> None:
    if value is not None and (not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0):
        raise ValidationError(f"{field} must be a non-negative number or null")


def _parse_timestamp(value: Any, field: str) -> datetime:
    timestamp = _require_string(value, field)
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValidationError(f"{field} must be an ISO-8601 timestamp") from error
    if parsed.tzinfo is None:
        raise ValidationError(f"{field} must include a timezone")
    return parsed


def _validate_frozen_conditions(value: Any) -> None:
    conditions = _require_mapping(value, "frozen_conditions")
    for field in ("code_revision", "rules_version", "fixture_or_seed_source"):
        _require_string(conditions.get(field), f"frozen_conditions.{field}")
    challenger = _require_mapping(conditions.get("challenger"), "frozen_conditions.challenger")
    for field in ("kind", "identifier", "model_or_checkpoint", "configuration"):
        _require_string(challenger.get(field), f"frozen_conditions.challenger.{field}")
    handwritten = _require_mapping(
        conditions.get("handwritten_evaluator"), "frozen_conditions.handwritten_evaluator"
    )
    for field in ("identifier", "configuration"):
        _require_string(handwritten.get(field), f"frozen_conditions.handwritten_evaluator.{field}")
    execution = _require_mapping(conditions.get("execution"), "frozen_conditions.execution")
    for field in ("runner_type", "hardware"):
        _require_string(execution.get(field), f"frozen_conditions.execution.{field}")
    worker_count = execution.get("worker_count")
    if not isinstance(worker_count, int) or isinstance(worker_count, bool) or worker_count < 1:
        raise ValidationError("frozen_conditions.execution.worker_count must be a positive integer")
    decision_budget = execution.get("decision_time_budget_ms")
    if not isinstance(decision_budget, (int, float)) or isinstance(decision_budget, bool) or decision_budget <= 0:
        raise ValidationError(
            "frozen_conditions.execution.decision_time_budget_ms must be a positive number"
        )


def _validate_pipeline(value: Any) -> dict[str, Any]:
    pipeline = _require_mapping(value, "pipeline")
    started_at = _parse_timestamp(pipeline.get("started_at"), "pipeline.started_at")
    ended_at = pipeline.get("ended_at")
    if ended_at is not None:
        if _parse_timestamp(ended_at, "pipeline.ended_at") < started_at:
            raise ValidationError("pipeline.ended_at cannot precede pipeline.started_at")
    for field in (
        "candidate_pipeline_elapsed_seconds",
        "final_evaluation_elapsed_seconds",
        "total_experiment_elapsed_seconds",
    ):
        _require_non_negative_number_or_null(pipeline.get(field), f"pipeline.{field}")
    cycles = _require_list(pipeline.get("cycles"), "pipeline.cycles")
    cycle_ids: set[str] = set()
    cycle_starts: list[datetime] = []
    for cycle in cycles:
        item = _require_mapping(cycle, "pipeline.cycles[]")
        cycle_id = _require_string(item.get("cycle_id"), "pipeline.cycles[].cycle_id")
        if cycle_id in cycle_ids:
            raise ValidationError(f"duplicate pipeline cycle_id: {cycle_id}")
        cycle_ids.add(cycle_id)
        cycle_started_at = _parse_timestamp(item.get("started_at"), "pipeline.cycles[].started_at")
        cycle_ended_at = _parse_timestamp(item.get("ended_at"), "pipeline.cycles[].ended_at")
        if cycle_ended_at < cycle_started_at:
            raise ValidationError("pipeline.cycles[].ended_at cannot precede started_at")
        if cycle_started_at < started_at:
            raise ValidationError("pipeline cycles cannot start before pipeline.started_at")
        if ended_at is not None and cycle_ended_at > _parse_timestamp(ended_at, "pipeline.ended_at"):
            raise ValidationError("pipeline cycles cannot end after pipeline.ended_at")
        cycle_starts.append(cycle_started_at)
        _require_mapping(item.get("data_volume"), "pipeline.cycles[].data_volume")
        _require_non_negative_number_or_null(
            item.get("elapsed_seconds"), "pipeline.cycles[].elapsed_seconds"
        )
        _require_mapping(item.get("diagnostics"), "pipeline.cycles[].diagnostics")
        _require_string(item.get("interim_result"), "pipeline.cycles[].interim_result")
    if cycle_starts != sorted(cycle_starts):
        raise ValidationError("pipeline cycles must be ordered by started_at")
    return pipeline


def _validate_sources(value: Any) -> list[Any]:
    sources = _require_list(value, "data_sources")
    source_ids: set[str] = set()
    for source in sources:
        item = _require_mapping(source, "data_sources[]")
        source_id = _require_string(item.get("source_id"), "data_sources[].source_id")
        if source_id in source_ids:
            raise ValidationError(f"duplicate data source_id: {source_id}")
        source_ids.add(source_id)
        if item.get("role") not in SOURCE_ROLES:
            raise ValidationError(f"data_sources[].role must be one of {sorted(SOURCE_ROLES)}")
    return sources


def _validate_raw_evidence(value: Any) -> list[Any]:
    evidence = _require_list(value, "raw_evidence")
    for item in evidence:
        reference = _require_mapping(item, "raw_evidence[]")
        _require_string(reference.get("reference"), "raw_evidence[].reference")
        _require_string(reference.get("description"), "raw_evidence[].description")
    return evidence


def _validate_amendment(amendment: Any) -> None:
    item = _require_mapping(amendment, "amendments[]")
    amendment_id = _require_string(item.get("amendment_id"), "amendments[].amendment_id")
    if not AMENDMENT_ID_PATTERN.fullmatch(amendment_id):
        raise ValidationError("amendments[].amendment_id must start with 'amd-'")
    _parse_timestamp(item.get("amended_at"), "amendments[].amended_at")
    _require_string(item.get("kind"), "amendments[].kind")
    _require_string(item.get("summary"), "amendments[].summary")
    if "measurements" in item:
        raise ValidationError("amendments cannot replace completed measurements")
    for field in ("interpretation", "next_decision", "strongest_result"):
        if field in item:
            _require_string(item[field], f"amendments[].{field}")
    if "measurement_correction" in item:
        correction = _require_mapping(item["measurement_correction"], "amendments[].measurement_correction")
        _require_string(
            correction.get("measurement_id"), "amendments[].measurement_correction.measurement_id"
        )
        corrected_fields = _require_mapping(
            correction.get("corrected_fields"), "amendments[].measurement_correction.corrected_fields"
        )
        if not corrected_fields:
            raise ValidationError("amendments[].measurement_correction.corrected_fields must not be empty")
        _require_string(correction.get("reason"), "amendments[].measurement_correction.reason")


def validate_record(record: Any) -> dict[str, Any]:
    """Validate one JSON Experiment record and return it for convenient piping."""

    item = _require_mapping(record, "record")
    if item.get("record_schema_version") != RECORD_SCHEMA_VERSION:
        raise ValidationError(f"record_schema_version must be {RECORD_SCHEMA_VERSION}")

    experiment_id = _require_string(item.get("experiment_id"), "experiment_id")
    if not EXPERIMENT_ID_PATTERN.fullmatch(experiment_id):
        raise ValidationError("experiment_id must start with 'exp-' and use lowercase letters, digits, or hyphens")
    created_at = _parse_timestamp(item.get("created_at"), "created_at")

    status = item.get("status")
    if status not in RECORD_STATUSES:
        raise ValidationError(f"status must be one of {sorted(RECORD_STATUSES)}")
    for field in ("hypothesis", "controlled_change", "interpretation", "next_decision"):
        _require_string(item.get(field), field)

    _validate_frozen_conditions(item.get("frozen_conditions"))
    pipeline = _validate_pipeline(item.get("pipeline"))
    sources = _validate_sources(item.get("data_sources"))
    evidence = _validate_raw_evidence(item.get("raw_evidence"))
    authorship = _require_mapping(item.get("authorship"), "authorship")
    for field in ("hypothesis", "interpretation", "next_decision"):
        if authorship.get(field) not in AUTHOR_TYPES:
            raise ValidationError(f"authorship.{field} must be one of {sorted(AUTHOR_TYPES)}")

    evidence_quality = item.get("evidence_quality")
    if evidence_quality not in EVIDENCE_QUALITIES:
        raise ValidationError(f"evidence_quality must be one of {sorted(EVIDENCE_QUALITIES)}")

    promotion_gate = _require_mapping(item.get("promotion_gate"), "promotion_gate")
    _require_string(promotion_gate.get("gate_version"), "promotion_gate.gate_version")
    if promotion_gate.get("state") not in GATE_STATES:
        raise ValidationError(f"promotion_gate.state must be one of {sorted(GATE_STATES)}")
    snapshot = _require_mapping(promotion_gate.get("snapshot"), "promotion_gate.snapshot")
    if not snapshot:
        raise ValidationError("promotion_gate.snapshot must not be empty")

    measurements = _require_list(item.get("measurements"), "measurements")
    measurement_ids: set[str] = set()
    for measurement in measurements:
        measurement = _require_mapping(measurement, "measurements[]")
        measurement_id = _require_string(measurement.get("measurement_id"), "measurements[].measurement_id")
        if measurement_id in measurement_ids:
            raise ValidationError(f"duplicate measurement_id: {measurement_id}")
        measurement_ids.add(measurement_id)
        _parse_timestamp(measurement.get("recorded_at"), "measurements[].recorded_at")
        raw_metrics = _require_mapping(measurement.get("raw_metrics"), "measurements[].raw_metrics")
        if not raw_metrics:
            raise ValidationError("measurements[].raw_metrics must not be empty")
    if status == "completed" and not measurements:
        raise ValidationError("completed records require at least one measurement object")
    if status == "completed" and not sources:
        raise ValidationError("completed records require at least one data source")
    if status == "completed" and not evidence:
        raise ValidationError("completed records require at least one raw evidence reference")
    if status == "completed" and promotion_gate["state"] == "not_assessed":
        raise ValidationError("completed records require an assessed promotion_gate.state")
    if status == "completed":
        if pipeline.get("ended_at") is None:
            raise ValidationError("completed records require pipeline.ended_at")
        for field in (
            "candidate_pipeline_elapsed_seconds",
            "final_evaluation_elapsed_seconds",
            "total_experiment_elapsed_seconds",
        ):
            if pipeline[field] is None:
                raise ValidationError(f"completed records require pipeline.{field}")
        if not pipeline["cycles"]:
            raise ValidationError("completed records require at least one pipeline cycle")
        for cycle in pipeline["cycles"]:
            if cycle["elapsed_seconds"] is None:
                raise ValidationError("completed pipeline cycles require elapsed_seconds")
            if not cycle["data_volume"]:
                raise ValidationError("completed pipeline cycles require data_volume")
            if not cycle["diagnostics"]:
                raise ValidationError("completed pipeline cycles require diagnostics")
    if status == "invalidated":
        _require_string(item.get("invalidation_reason"), "invalidation_reason")

    if "strongest_result" in item and item["strongest_result"] is not None:
        _require_string(item["strongest_result"], "strongest_result")

    amendments = _require_list(item.get("amendments"), "amendments")
    amendment_ids: set[str] = set()
    amendment_times: list[datetime] = []
    for amendment in amendments:
        _validate_amendment(amendment)
        amendment_id = amendment["amendment_id"]
        if amendment_id in amendment_ids:
            raise ValidationError(f"duplicate amendment_id: {amendment_id}")
        amendment_ids.add(amendment_id)
        amended_at = _parse_timestamp(amendment["amended_at"], "amendments[].amended_at")
        if amended_at < created_at:
            raise ValidationError("amendments cannot predate created_at")
        amendment_times.append(amended_at)
    if amendment_times != sorted(amendment_times):
        raise ValidationError("amendments must be ordered by amended_at")
    measurement_times = {measurement["measurement_id"]: _parse_timestamp(measurement["recorded_at"], "measurements[].recorded_at") for measurement in measurements}
    for amendment, amended_at in zip(amendments, amendment_times):
        if "measurement_correction" not in amendment:
            continue
        correction = amendment["measurement_correction"]
        measurement_id = correction["measurement_id"]
        if measurement_id not in measurement_times:
            raise ValidationError(f"measurement correction references unknown measurement_id: {measurement_id}")
        if amended_at < measurement_times[measurement_id]:
            raise ValidationError("measurement correction cannot predate the measurement it corrects")
    return item


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ValidationError(f"missing JSON file: {path}") from error
    except json.JSONDecodeError as error:
        raise ValidationError(f"invalid JSON in {path}: {error.msg}") from error


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _record_path(root: Path, experiment_id: str) -> Path:
    return root / "records" / f"{experiment_id}.json"


def _effective_value(record: dict[str, Any], field: str) -> Any:
    value = record.get(field)
    for amendment in record["amendments"]:
        if field in amendment:
            value = amendment[field]
    return value


def catalog_entry(record: dict[str, Any]) -> dict[str, Any]:
    """Return the compact discovery fields for a validated Experiment record."""

    return {
        "experiment_id": record["experiment_id"],
        "record_path": f"records/{record['experiment_id']}.json",
        "status": record["status"],
        "hypothesis": record["hypothesis"],
        "controlled_change": record["controlled_change"],
        "gate_state": record["promotion_gate"]["state"],
        "evidence_quality": record["evidence_quality"],
        "strongest_result": _effective_value(record, "strongest_result"),
        "next_decision": _effective_value(record, "next_decision"),
    }


def render_view(record: dict[str, Any]) -> str:
    """Derive the human-readable view solely from the JSON Experiment record."""

    lines = [
        f"# Experiment {record['experiment_id']}",
        "",
        f"- Status: {record['status']}",
        f"- Record schema: {record['record_schema_version']}",
        f"- Created: {record['created_at']}",
        f"- Evidence quality: {record['evidence_quality']}",
        f"- Promotion gate: {record['promotion_gate']['gate_version']} ({record['promotion_gate']['state']})",
        "",
        "## Hypothesis",
        "",
        record["hypothesis"],
        "",
        "## Controlled change",
        "",
        record["controlled_change"],
        "",
        "## Frozen conditions",
        "",
        "```json",
        json.dumps(record["frozen_conditions"], indent=2, sort_keys=True),
        "```",
        "",
        "## Measurements",
        "",
        "```json",
        json.dumps(record["measurements"], indent=2, sort_keys=True),
        "```",
        "",
        "## Interpretation",
        "",
        _effective_value(record, "interpretation"),
        "",
        "## Next decision",
        "",
        _effective_value(record, "next_decision"),
    ]
    strongest_result = _effective_value(record, "strongest_result")
    if strongest_result:
        lines.extend(["", "## Strongest result", "", strongest_result])
    if record["status"] == "invalidated":
        lines.extend(["", "## Invalidation reason", "", record["invalidation_reason"]])
    if record["amendments"]:
        lines.extend(["", "## Amendments", ""])
        for amendment in record["amendments"]:
            lines.extend(
                [
                    f"### {amendment['amendment_id']} ({amendment['amended_at']})",
                    "",
                    f"{amendment['kind']}: {amendment['summary']}",
                    "",
                ]
            )
            if "measurement_correction" in amendment:
                lines.extend(
                    [
                        "```json",
                        json.dumps(amendment["measurement_correction"], indent=2, sort_keys=True),
                        "```",
                        "",
                    ]
                )
    return "\n".join(lines).rstrip() + "\n"


def rebuild(root: Path) -> None:
    """Regenerate the catalog and views from durable records in deterministic order."""

    records_directory = root / "records"
    views_directory = root / "views"
    records: list[dict[str, Any]] = []
    experiment_ids: set[str] = set()
    expected_view_paths: set[Path] = set()
    for path in sorted(records_directory.glob("*.json")):
        record = validate_record(_load_json(path))
        if path.stem != record["experiment_id"]:
            raise ValidationError(
                f"record filename {path.name!r} must match experiment_id {record['experiment_id']!r}"
            )
        if record["experiment_id"] in experiment_ids:
            raise ValidationError(f"duplicate experiment_id: {record['experiment_id']}")
        experiment_ids.add(record["experiment_id"])
        records.append(record)
        view_path = views_directory / f"{record['experiment_id']}.md"
        expected_view_paths.add(view_path)
        view_path.parent.mkdir(parents=True, exist_ok=True)
        view_path.write_text(render_view(record), encoding="utf-8")
    if views_directory.exists():
        for view_path in views_directory.glob("*.md"):
            if view_path not in expected_view_paths:
                view_path.unlink()
    records.sort(key=lambda record: record["experiment_id"])
    _write_json(
        root / "catalog.json",
        {
            "catalog_schema_version": CATALOG_SCHEMA_VERSION,
            "records": [catalog_entry(record) for record in records],
        },
    )


def _validate_update(previous: dict[str, Any], replacement: dict[str, Any]) -> None:
    if previous["experiment_id"] != replacement["experiment_id"]:
        raise ValidationError("experiment_id cannot change for an existing record")
    if previous["created_at"] != replacement["created_at"]:
        raise ValidationError("created_at cannot change for an existing record")
    if previous["frozen_conditions"] != replacement["frozen_conditions"]:
        raise ValidationError("frozen_conditions cannot change for an existing record")
    previous_measurements = previous["measurements"]
    replacement_measurements = replacement["measurements"]
    if replacement_measurements[: len(previous_measurements)] != previous_measurements:
        raise ValidationError("existing measurements are immutable; new measurements may only be appended")
    previous_amendments = previous["amendments"]
    replacement_amendments = replacement["amendments"]
    if replacement_amendments[: len(previous_amendments)] != previous_amendments:
        raise ValidationError("existing amendments are immutable; new amendments may only be appended")
    if previous["status"] in TERMINAL_STATUSES:
        raise ValidationError(
            f"{previous['status']} records are historical facts; append an amendment instead of replacing them"
        )
    if replacement["status"] not in ALLOWED_TRANSITIONS[previous["status"]]:
        raise ValidationError(
            f"invalid lifecycle transition: {previous['status']} -> {replacement['status']}"
        )


def write_record(root: Path, record: dict[str, Any]) -> None:
    """Create a record or update a non-terminal record, then rebuild discovery files."""

    record = validate_record(record)
    path = _record_path(root, record["experiment_id"])
    if path.exists():
        _validate_update(validate_record(_load_json(path)), record)
    _write_json(path, record)
    rebuild(root)


def append_amendment(root: Path, experiment_id: str, amendment: dict[str, Any]) -> None:
    """Append a dated amendment without permitting any measurement replacement."""

    path = _record_path(root, experiment_id)
    record = validate_record(_load_json(path))
    _validate_amendment(amendment)
    if amendment["amendment_id"] in {item["amendment_id"] for item in record["amendments"]}:
        raise ValidationError(f"duplicate amendment_id: {amendment['amendment_id']}")
    amended_at = _parse_timestamp(amendment["amended_at"], "amendment.amended_at")
    if record["amendments"] and amended_at < _parse_timestamp(
        record["amendments"][-1]["amended_at"], "amendments[].amended_at"
    ):
        raise ValidationError("amendment amended_at must not precede the previous amendment")
    record["amendments"].append(amendment)
    validate_record(record)
    _write_json(path, record)
    rebuild(root)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _arena_count(values: Any, key: str) -> int:
    mapping = _require_mapping(values, "merged Arena accounting")
    value = mapping.get(key, 0)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValidationError(f"merged Arena accounting {key!r} must be a non-negative integer")
    return value


def _append_unique_by_key(values: list[dict[str, Any]], item: dict[str, Any], key: str) -> list[dict[str, Any]]:
    if any(existing[key] == item[key] for existing in values):
        return values
    return [*values, item]


def _arena_search_observation(arena: dict[str, Any], agent: str) -> dict[str, Any]:
    source = _require_mapping(arena.get(f"{agent}_search"), f"merged Arena {agent}_search")
    fields = ("decisions", "mean_decision_ms", "max_decision_ms", "simulations")
    result: dict[str, Any] = {}
    for field in fields:
        value = source.get(field)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
            raise ValidationError(f"merged Arena {agent}_search.{field} must be a non-negative number")
        result[field] = value
    return result


def _assert_arena_matches_frozen_conditions(record: dict[str, Any], arena: dict[str, Any]) -> None:
    conditions = record["frozen_conditions"]
    expected_fixture = f"{arena.get('arena_suite_version')}:{arena.get('preset')}:{arena.get('seed_base')}"
    if conditions["rules_version"] != arena.get("rules_version"):
        raise ValidationError("merged Arena rules_version does not match frozen_conditions")
    if conditions["fixture_or_seed_source"] != expected_fixture:
        raise ValidationError("merged Arena fixture/seed provenance does not match frozen_conditions")
    challenger = conditions["challenger"]
    if challenger["kind"] != str(arena.get("challenger_evaluator", "not_recorded")):
        raise ValidationError("merged Arena Challenger AI kind does not match frozen_conditions")
    if challenger["identifier"] != str(arena.get("challenger_profile", "not_recorded")):
        raise ValidationError("merged Arena Challenger AI identifier does not match frozen_conditions")
    if challenger["model_or_checkpoint"] != str(arena.get("checkpoint_source") or "not_recorded"):
        raise ValidationError("merged Arena checkpoint identity does not match frozen_conditions")
    if challenger["configuration"] != _canonical_json(arena.get("challenger_settings", {})):
        raise ValidationError("merged Arena Challenger configuration does not match frozen_conditions")
    handwritten = conditions["handwritten_evaluator"]
    if handwritten["identifier"] != str(arena.get("champion_profile", "not_recorded")):
        raise ValidationError("merged Arena Handwritten evaluator identifier does not match frozen_conditions")
    if handwritten["configuration"] != _canonical_json(arena.get("champion_settings", {})):
        raise ValidationError("merged Arena Handwritten evaluator configuration does not match frozen_conditions")


def compile_merged_arena(
    root: Path,
    experiment_id: str,
    arena: dict[str, Any],
    recorded_at: str,
    arena_started_at: str,
    pipeline_ended_at: str,
    candidate_pipeline_elapsed_seconds: float,
    final_evaluation_elapsed_seconds: float,
    total_experiment_elapsed_seconds: float,
    raw_artifact_reference: str,
) -> None:
    """Normalize one merged Arena artifact into an aggregate completed Experiment record."""

    record = validate_record(_load_json(_record_path(root, experiment_id)))
    if record["status"] not in {"planned", "in_progress"}:
        raise ValidationError("only planned or in-progress records can compile a merged Arena result")
    _require_mapping(arena, "merged Arena artifact")
    for field in ("arena_suite_version", "preset", "seed_base", "rules_version"):
        if field not in arena:
            raise ValidationError(f"merged Arena artifact is missing {field}")
    _assert_arena_matches_frozen_conditions(record, arena)
    counts = _require_mapping(arena.get("counts"), "merged Arena counts")
    challenger_wins = _arena_count(counts, "challenger")
    handwritten_wins = _arena_count(counts, "champion")
    terminal_draws = _arena_count(counts, "draw")
    unresolved_games = _arena_count(counts, "unresolved")
    resolved_games = challenger_wins + handwritten_wins + terminal_draws
    pair_counts = _require_mapping(arena.get("pair_counts", {}), "merged Arena pair_counts")
    source_id = f"{arena['arena_suite_version']}:{arena['preset']}:{arena['seed_base']}"
    record["status"] = "completed"
    record["evidence_quality"] = "reproducible_raw_output"
    record["promotion_gate"]["state"] = "diagnostic_only"
    record["data_sources"] = _append_unique_by_key(
        record["data_sources"], {"source_id": source_id, "role": "familiar_evaluation"}, "source_id"
    )
    record["raw_evidence"] = _append_unique_by_key(
        record["raw_evidence"],
        {"reference": _require_string(raw_artifact_reference, "raw_artifact_reference"), "description": "Merged Arena result"},
        "reference",
    )
    arena_cycle = {
        "cycle_id": f"arena-{source_id}",
        "started_at": arena_started_at,
        "ended_at": pipeline_ended_at,
        "data_volume": {
            "games": int(arena.get("games_played", 0)),
            "matched_pairs": int(arena.get("pairs_played", 0)),
            "generation_shards": int(arena.get("generation_shards", 0)),
        },
        "elapsed_seconds": final_evaluation_elapsed_seconds,
        "diagnostics": {"resolved_games": resolved_games, "unresolved_games": unresolved_games},
        "interim_result": "Merged Arena evaluation completed.",
    }
    record["pipeline"].update(
        {
            "ended_at": pipeline_ended_at,
            "candidate_pipeline_elapsed_seconds": candidate_pipeline_elapsed_seconds,
            "final_evaluation_elapsed_seconds": final_evaluation_elapsed_seconds,
            "total_experiment_elapsed_seconds": total_experiment_elapsed_seconds,
            "cycles": [*record["pipeline"]["cycles"], arena_cycle],
        }
    )
    record["measurements"].append(
        {
            "measurement_id": f"arena-{source_id}",
            "recorded_at": recorded_at,
            "raw_metrics": {
                "arena_metadata": {
                    "manifest_schema_version": arena.get("manifest_schema_version"),
                    "arena_suite_version": arena["arena_suite_version"],
                    "preset": arena["preset"],
                    "seed_base": arena["seed_base"],
                    "map_profile": arena.get("map_profile", "not_recorded"),
                },
                "game_accounting": {
                    "challenger_wins": challenger_wins,
                    "handwritten_wins": handwritten_wins,
                    "terminal_draws": terminal_draws,
                    "unresolved_games": unresolved_games,
                    "resolved_games": resolved_games,
                },
                "matched_pair_accounting": {
                    "challenger_wins": _arena_count(pair_counts, "challenger"),
                    "handwritten_wins": _arena_count(pair_counts, "champion"),
                    "ties": _arena_count(pair_counts, "tie"),
                    "unresolved_pairs": _arena_count(pair_counts, "unresolved"),
                },
                "matched_pair_results_by_family": arena.get("pair_family_counts", {}),
                "termination_reasons": arena.get("termination_counts", {}),
                "per_family_outcomes": arena.get("family_counts", {}),
                "per_group_outcomes": arena.get("challenger_faction_counts", {}),
                "winner_group_outcomes": arena.get("winner_faction_counts", {}),
                "search_observations": {
                    "handwritten": _arena_search_observation(arena, "champion"),
                    "challenger": _arena_search_observation(arena, "challenger"),
                },
            },
        }
    )
    record["strongest_result"] = (
        f"{challenger_wins} Challenger AI wins, {handwritten_wins} Handwritten evaluator wins, "
        f"and {terminal_draws} terminal draws across {resolved_games} Resolved games."
    )
    write_record(root, record)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("write", "validate", "amend", "rebuild", "compile-arena"):
        subparsers.add_parser(name)

    write = subparsers.choices["write"]
    write.add_argument("--root", required=True, type=Path)
    write.add_argument("--record", required=True, type=Path)

    validate = subparsers.choices["validate"]
    validate.add_argument("--record", required=True, type=Path)

    amend = subparsers.choices["amend"]
    amend.add_argument("--root", required=True, type=Path)
    amend.add_argument("--experiment-id", required=True)
    amend.add_argument("--amendment", required=True, type=Path)

    rebuild = subparsers.choices["rebuild"]
    rebuild.add_argument("--root", required=True, type=Path)

    compile_arena = subparsers.choices["compile-arena"]
    compile_arena.add_argument("--root", required=True, type=Path)
    compile_arena.add_argument("--experiment-id", required=True)
    compile_arena.add_argument("--arena", required=True, type=Path)
    compile_arena.add_argument("--recorded-at", required=True)
    compile_arena.add_argument("--arena-started-at", required=True)
    compile_arena.add_argument("--pipeline-ended-at", required=True)
    compile_arena.add_argument("--candidate-pipeline-elapsed-seconds", required=True, type=float)
    compile_arena.add_argument("--final-evaluation-elapsed-seconds", required=True, type=float)
    compile_arena.add_argument("--total-experiment-elapsed-seconds", required=True, type=float)
    compile_arena.add_argument("--raw-artifact-reference", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.command == "validate":
            validate_record(_load_json(args.record))
        elif args.command == "write":
            write_record(args.root, _load_json(args.record))
        elif args.command == "amend":
            append_amendment(args.root, args.experiment_id, _load_json(args.amendment))
        elif args.command == "compile-arena":
            compile_merged_arena(
                args.root,
                args.experiment_id,
                _load_json(args.arena),
                args.recorded_at,
                args.arena_started_at,
                args.pipeline_ended_at,
                args.candidate_pipeline_elapsed_seconds,
                args.final_evaluation_elapsed_seconds,
                args.total_experiment_elapsed_seconds,
                args.raw_artifact_reference,
            )
        else:
            rebuild(args.root)
    except ValidationError as error:
        print(f"Experiment record validation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
