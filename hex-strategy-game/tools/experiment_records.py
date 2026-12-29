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
BACKFILL_KINDS = {"untracked", "frozen_conditions_contradiction"}
BACKFILL_QUESTION_PROVENANCE = {"inferred_from_receipt", "unknown"}
EXPERIMENT_ID_PATTERN = re.compile(r"^exp-[a-z0-9][a-z0-9-]*$")
AMENDMENT_ID_PATTERN = re.compile(r"^amd-[a-z0-9][a-z0-9-]*$")
COMMIT_SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
TERMINAL_STATUSES = {"completed", "invalidated"}
ALLOWED_TRANSITIONS = {
    "planned": {"planned", "in_progress", "completed", "invalidated"},
    "in_progress": {"in_progress", "completed", "invalidated"},
}


class ValidationError(ValueError):
    """Raised when a record cannot enter the durable Experiment history."""


class FrozenConditionsMismatch(ValidationError):
    """Raised when observed Arena evidence conflicts with a planned record."""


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


def _validate_frozen_conditions(value: Any, allow_unrecorded_execution: bool = False) -> None:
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
    if worker_count == "not_recorded" and allow_unrecorded_execution:
        pass
    elif not isinstance(worker_count, int) or isinstance(worker_count, bool) or worker_count < 1:
        raise ValidationError("frozen_conditions.execution.worker_count must be a positive integer")
    decision_budget = execution.get("decision_time_budget_ms")
    if decision_budget == "not_recorded" and allow_unrecorded_execution:
        return
    if not isinstance(decision_budget, (int, float)) or isinstance(decision_budget, bool) or decision_budget <= 0:
        raise ValidationError(
            "frozen_conditions.execution.decision_time_budget_ms must be a positive number"
        )


def _validate_run_binding(value: Any, frozen_conditions: dict[str, Any]) -> dict[str, Any]:
    """Validate the one immutable AI Arena Workflow attempt for a plan."""

    binding = _require_mapping(value, "run_binding")
    if binding.get("workflow_name") != "AI Arena":
        raise ValidationError("run_binding.workflow_name must be 'AI Arena'")
    for field in ("source_run_id", "source_run_attempt"):
        number = binding.get(field)
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            raise ValidationError(f"run_binding.{field} must be a positive integer")
    commit_sha = _require_string(binding.get("commit_sha"), "run_binding.commit_sha")
    if not COMMIT_SHA_PATTERN.fullmatch(commit_sha):
        raise ValidationError("run_binding.commit_sha must be a lowercase 40-character Git commit SHA")
    if frozen_conditions["code_revision"] != f"git:{commit_sha}":
        raise ValidationError("run_binding.commit_sha must match frozen_conditions.code_revision")
    return binding


def validate_arena_receipt(value: Any) -> dict[str, Any]:
    """Validate the compact handoff artifact emitted by a manual AI Arena run."""

    receipt = _require_mapping(value, "lifecycle receipt")
    if receipt.get("receipt_schema_version") != 1:
        raise ValidationError("lifecycle receipt.receipt_schema_version must be 1")
    experiment = _require_mapping(receipt.get("experiment"), "lifecycle receipt.experiment")
    tracking_state = experiment.get("tracking_state")
    experiment_id = experiment.get("experiment_id")
    if tracking_state == "planned":
        experiment_id = _require_string(experiment_id, "lifecycle receipt.experiment.experiment_id")
        if not EXPERIMENT_ID_PATTERN.fullmatch(experiment_id):
            raise ValidationError("lifecycle receipt.experiment.experiment_id must be a valid Experiment ID")
    elif tracking_state == "untracked":
        if experiment_id is not None:
            raise ValidationError("untracked lifecycle receipts must set experiment_id to null")
    else:
        raise ValidationError("lifecycle receipt.experiment.tracking_state must be 'planned' or 'untracked'")
    for field in ("source_run_id", "source_run_attempt"):
        number = receipt.get(field)
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            raise ValidationError(f"lifecycle receipt.{field} must be a positive integer")
    commit_sha = _require_string(receipt.get("commit_sha"), "lifecycle receipt.commit_sha")
    if not COMMIT_SHA_PATTERN.fullmatch(commit_sha):
        raise ValidationError("lifecycle receipt.commit_sha must be a lowercase 40-character Git commit SHA")
    _require_string(receipt.get("merged_artifact_name"), "lifecycle receipt.merged_artifact_name")
    return receipt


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
        if "source_ids" in item:
            source_ids = _require_list(item["source_ids"], "pipeline.cycles[].source_ids")
            for source_id in source_ids:
                _require_string(source_id, "pipeline.cycles[].source_ids[]")
        if "identity" in item:
            identity = _require_mapping(item["identity"], "pipeline.cycles[].identity")
            for field in ("code_revision", "model_or_checkpoint"):
                _require_string(identity.get(field), f"pipeline.cycles[].identity.{field}")
        if "raw_artifact_references" in item:
            _validate_raw_evidence(item["raw_artifact_references"])
    if cycle_starts != sorted(cycle_starts):
        raise ValidationError("pipeline cycles must be ordered by started_at")
    if "training_source_ids" in pipeline:
        training_source_ids = _require_list(pipeline["training_source_ids"], "pipeline.training_source_ids")
        seen_source_ids: set[str] = set()
        for source_id in training_source_ids:
            source_id = _require_string(source_id, "pipeline.training_source_ids[]")
            if source_id in seen_source_ids:
                raise ValidationError(f"duplicate pipeline training source_id: {source_id}")
            seen_source_ids.add(source_id)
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


def _validate_promotion_gate(value: Any, status: str) -> dict[str, Any]:
    promotion_gate = _require_mapping(value, "promotion_gate")
    _require_string(promotion_gate.get("gate_version"), "promotion_gate.gate_version")
    if promotion_gate.get("state") not in GATE_STATES:
        raise ValidationError(f"promotion_gate.state must be one of {sorted(GATE_STATES)}")
    snapshot = _require_mapping(promotion_gate.get("snapshot"), "promotion_gate.snapshot")
    if not snapshot:
        raise ValidationError("promotion_gate.snapshot must not be empty")
    assessment = promotion_gate.get("eligibility_assessment")
    if assessment is None:
        return promotion_gate
    assessment = _require_mapping(assessment, "promotion_gate.eligibility_assessment")
    if not isinstance(assessment.get("eligible"), bool):
        raise ValidationError("promotion_gate.eligibility_assessment.eligible must be a boolean")
    for field in ("checks", "outcome_checks", "blocking_reasons"):
        _require_list(assessment.get(field), f"promotion_gate.eligibility_assessment.{field}")
    for check_group in ("checks", "outcome_checks"):
        for check in assessment[check_group]:
            check = _require_mapping(check, f"promotion_gate.eligibility_assessment.{check_group}[]")
            _require_string(check.get("check_id"), f"promotion_gate.eligibility_assessment.{check_group}[].check_id")
            if not isinstance(check.get("passed"), bool):
                raise ValidationError(
                    f"promotion_gate.eligibility_assessment.{check_group}[].passed must be a boolean"
                )
            _require_string(check.get("detail"), f"promotion_gate.eligibility_assessment.{check_group}[].detail")
    for reason in assessment["blocking_reasons"]:
        _require_string(reason, "promotion_gate.eligibility_assessment.blocking_reasons[]")
    checks = assessment["checks"]
    outcome_checks = assessment["outcome_checks"]
    calculated_eligibility = all(check["passed"] for check in checks)
    if assessment["eligible"] != calculated_eligibility:
        raise ValidationError("promotion_gate.eligibility_assessment.eligible must match its integrity checks")
    expected_reasons = [check["detail"] for check in checks if not check["passed"]]
    if assessment["blocking_reasons"] != expected_reasons:
        raise ValidationError("promotion_gate.eligibility_assessment.blocking_reasons must explain failed integrity checks")
    if status == "completed":
        if not checks or not outcome_checks:
            raise ValidationError("completed records require Promotion gate integrity and outcome checks")
        expected_state = (
            "diagnostic_only"
            if not calculated_eligibility
            else "eligible_pass"
            if all(check["passed"] for check in outcome_checks)
            else "eligible_fail"
        )
        if promotion_gate["state"] != expected_state:
            raise ValidationError("promotion_gate.state must match its eligibility assessment")
    return promotion_gate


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


def _validate_backfill(value: Any) -> dict[str, Any]:
    """Validate the explicit retrospective provenance for an off-plan record."""

    backfill = _require_mapping(value, "backfill")
    if backfill.get("kind") not in BACKFILL_KINDS:
        raise ValidationError(f"backfill.kind must be one of {sorted(BACKFILL_KINDS)}")
    source_run = _require_mapping(backfill.get("source_run"), "backfill.source_run")
    if source_run.get("workflow_name") != "AI Arena":
        raise ValidationError("backfill.source_run.workflow_name must be 'AI Arena'")
    for field in ("id", "attempt"):
        number = source_run.get(field)
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            raise ValidationError(f"backfill.source_run.{field} must be a positive integer")
    _require_string(backfill.get("source_artifact_reference"), "backfill.source_artifact_reference")
    original_experiment_id = backfill.get("original_experiment_id")
    if original_experiment_id is not None:
        original_experiment_id = _require_string(original_experiment_id, "backfill.original_experiment_id")
        if not EXPERIMENT_ID_PATTERN.fullmatch(original_experiment_id):
            raise ValidationError("backfill.original_experiment_id must be a valid Experiment ID or null")
    question = _require_mapping(backfill.get("question"), "backfill.question")
    if question.get("provenance") not in BACKFILL_QUESTION_PROVENANCE:
        raise ValidationError(
            f"backfill.question.provenance must be one of {sorted(BACKFILL_QUESTION_PROVENANCE)}"
        )
    value = _require_string(question.get("value"), "backfill.question.value")
    if question["provenance"] == "unknown" and value != "unknown":
        raise ValidationError("unknown Backfill questions must use the literal value 'unknown'")
    return backfill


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

    _validate_frozen_conditions(item.get("frozen_conditions"), allow_unrecorded_execution="backfill" in item)
    if "backfill" in item:
        _validate_backfill(item["backfill"])
    if "run_binding" in item:
        _validate_run_binding(item["run_binding"], item["frozen_conditions"])
        if status == "planned":
            raise ValidationError("planned records cannot contain a run_binding")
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

    promotion_gate = _validate_promotion_gate(item.get("promotion_gate"), status)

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
    if status == "completed" and "eligibility_assessment" not in promotion_gate:
        raise ValidationError("completed records require promotion_gate.eligibility_assessment")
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


EVALUATION_POOLS = {
    "diagnosis": "development",
    "selection": "validation",
    "confirmation": "sealed",
    "human_evaluation": "human",
}


def check_pools(record: dict[str, Any], registry: dict[str, Any], purpose: str) -> dict[str, set[int]]:
    """Validate the comparison and return the checked training seeds by source."""
    validate_record(record)
    datasets = _require_list(_require_mapping(registry, "registry").get("datasets"), "datasets")
    if set(registry) - {"datasets", "retired"}:
        raise ValidationError("unknown registry field")
    known = _load_json(Path(__file__).with_name("known_datasets.json"))
    # Phase 1 reserves entire public opening families for demonstrations.
    # Preserve the historical registry for older experiments. Transfer existing
    # reservations rather than admitting aliases with overlapping identities.
    demo_id = "phase1-arena-demonstrations"
    if any(s["source_id"] == demo_id and s["role"] == "targeted_human_example"
           for s in record["data_sources"]):
        historical = next(x for x in known["datasets"] if x["source_id"] == "balanced-seven")
        public = next(x for x in known["datasets"] if x["source_id"] == "arena-v4-other-public-openings")
        public["seeds"].remove(33377)
        historical.update(source_id=demo_id, training=True)
        historical["seeds"].append(33377)
        if record["frozen_conditions"]["fixture_or_seed_source"] == public["source_id"]:
            raise ValidationError("public fixture includes demonstration families")
    training_seeds = {}
    pools = {}
    identities = set()
    for dataset in known["datasets"] + datasets:
        item = _require_mapping(dataset, "dataset")
        if set(item) - {"source_id", "pool", "training", "seeds", "trace_sha256"}:
            raise ValidationError("unknown dataset field")
        source = _require_string(item.get("source_id"), "dataset.source_id")
        pool = _require_string(item.get("pool"), "dataset.pool")
        if source in pools or pool not in EVALUATION_POOLS.values():
            raise ValidationError("duplicate dataset or unknown pool")
        training = item.get("training", False)
        if type(training) is not bool or (training and pool != "development"):
            raise ValidationError("training requires dedicated development data")
        pools[source] = "training" if training else pool
        seeds = _require_list(item.get("seeds"), "dataset.seeds")
        traces = _require_list(item.get("trace_sha256", []), "dataset.trace_sha256")
        if not seeds or any(type(seed) is not int for seed in seeds):
            raise ValidationError("each dataset requires integer opening seeds")
        if any(not isinstance(t, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", t) for t in traces):
            raise ValidationError("expected SHA-256 trace digests")
        keys = set(seeds) | {t.lower() for t in traces}
        if identities.intersection(keys):
            raise ValidationError("datasets share an opening seed or trace")
        identities.update(keys)
        if training:
            training_seeds[source] = set(seeds)

    for source in _require_list(registry.get("retired", []), "retired"):
        if pools.get(_require_string(source, "retired[]")) != "sealed":
            raise ValidationError("only a registered sealed dataset can be retired")
        pools[source] = "development"

    fixture = record["frozen_conditions"]["fixture_or_seed_source"]
    training_ids = set(_require_list(record["pipeline"].get("training_source_ids"), "training_source_ids"))
    roles = {s["source_id"]: s["role"] for s in record["data_sources"]}
    if set(roles) != training_ids | {fixture} or fixture in training_ids:
        raise ValidationError("declare one evaluation fixture and all training sources")
    for source in training_ids:
        if roles[source] not in {"self_play_training", "targeted_human_example"} or pools.get(source) != "training":
            raise ValidationError("ineligible training source")
    if roles[fixture] not in {"familiar_evaluation", "unfamiliar_evaluation"}:
        raise ValidationError("evaluation fixture has a training role")
    if pools.get(fixture) != EVALUATION_POOLS[purpose]:
        raise ValidationError("fixture unavailable for requested purpose")
    return {source: training_seeds[source] for source in training_ids}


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
        "gate_version": record["promotion_gate"]["gate_version"],
        "full_game_review": "separate_review_required",
        "gate_state": record["promotion_gate"]["state"],
        "evidence_quality": record["evidence_quality"],
        "run_binding": record.get("run_binding"),
        "backfill": record.get("backfill"),
        "strongest_result": _effective_value(record, "strongest_result"),
        "next_decision": _effective_value(record, "next_decision"),
        "chronology": [
            {
                "cycle_id": cycle["cycle_id"],
                "started_at": cycle["started_at"],
                "ended_at": cycle["ended_at"],
            }
            for cycle in record["pipeline"]["cycles"]
        ],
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
        "- Stored gate outcomes are diagnostic only for new promotion decisions. Require separate full-game review.",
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
        "## Run binding",
        "",
        "```json",
        json.dumps(record.get("run_binding"), indent=2, sort_keys=True),
        "```",
        "",
        "## Promotion gate",
        "",
        "```json",
        json.dumps(record["promotion_gate"], indent=2, sort_keys=True),
        "```",
        "",
        "## Measurements",
        "",
        "```json",
        json.dumps(record["measurements"], indent=2, sort_keys=True),
        "```",
        "",
        "## Pipeline chronology",
        "",
        "```json",
        json.dumps(record["pipeline"], indent=2, sort_keys=True),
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
    if "backfill" in record:
        lines.extend(
            [
                "",
                "## Retrospective Backfill",
                "",
                "```json",
                json.dumps(record["backfill"], indent=2, sort_keys=True),
                "```",
            ]
        )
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
    previous_binding = previous.get("run_binding")
    replacement_binding = replacement.get("run_binding")
    if previous_binding is not None and replacement_binding != previous_binding:
        raise ValidationError("run_binding cannot change for an existing record")
    if previous["promotion_gate"]["gate_version"] != replacement["promotion_gate"]["gate_version"]:
        raise ValidationError("promotion_gate.gate_version cannot change for an existing record")
    if previous["promotion_gate"]["snapshot"] != replacement["promotion_gate"]["snapshot"]:
        raise ValidationError("promotion_gate.snapshot cannot change for an existing record")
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


def _append_data_sources(record: dict[str, Any], sources: list[dict[str, Any]]) -> None:
    """Add source-role facts without allowing a source to change its role."""

    existing_roles = {source["source_id"]: source["role"] for source in record["data_sources"]}
    for source in sources:
        source_id = source["source_id"]
        role = source["role"]
        if source_id in existing_roles:
            if existing_roles[source_id] != role:
                raise ValidationError(f"data source {source_id!r} cannot change role")
            continue
        record["data_sources"].append({"source_id": source_id, "role": role})
        existing_roles[source_id] = role


def _capture_cycle_input(value: Any) -> dict[str, Any]:
    """Validate the runner-owned facts that make a pipeline cycle meaningful."""

    cycle = _require_mapping(value, "cycle capture")
    for field in ("cycle_id", "started_at", "ended_at", "interim_result"):
        _require_string(cycle.get(field), f"cycle capture.{field}")
    started_at = _parse_timestamp(cycle["started_at"], "cycle capture.started_at")
    ended_at = _parse_timestamp(cycle["ended_at"], "cycle capture.ended_at")
    if ended_at < started_at:
        raise ValidationError("cycle capture.ended_at cannot precede started_at")
    data_sources = _require_list(cycle.get("data_sources", []), "cycle capture.data_sources")
    for source in data_sources:
        source = _require_mapping(source, "cycle capture.data_sources[]")
        _require_string(source.get("source_id"), "cycle capture.data_sources[].source_id")
        if source.get("role") not in SOURCE_ROLES:
            raise ValidationError(f"cycle capture.data_sources[].role must be one of {sorted(SOURCE_ROLES)}")
    source_ids = _require_list(cycle.get("source_ids", []), "cycle capture.source_ids")
    for source_id in source_ids:
        _require_string(source_id, "cycle capture.source_ids[]")
    if not data_sources and not source_ids:
        raise ValidationError("cycle capture requires data_sources or source_ids")
    _require_mapping(cycle.get("data_volume"), "cycle capture.data_volume")
    _require_non_negative_number_or_null(cycle.get("elapsed_seconds"), "cycle capture.elapsed_seconds")
    if cycle.get("elapsed_seconds") is None:
        raise ValidationError("cycle capture.elapsed_seconds must be recorded")
    _require_mapping(cycle.get("diagnostics"), "cycle capture.diagnostics")
    identity = _require_mapping(cycle.get("identity"), "cycle capture.identity")
    for field in ("code_revision", "model_or_checkpoint"):
        _require_string(identity.get(field), f"cycle capture.identity.{field}")
    evidence = _require_list(cycle.get("raw_evidence"), "cycle capture.raw_evidence")
    if not evidence:
        raise ValidationError("cycle capture.raw_evidence must not be empty")
    _validate_raw_evidence(evidence)
    return cycle


def start_experiment(root: Path, plan: dict[str, Any]) -> None:
    """Durably create a planned Experiment before its runner captures facts."""

    plan = validate_record(plan)
    if plan["status"] != "planned":
        raise ValidationError("fresh Experiment plans must start with status 'planned'")
    if _record_path(root, plan["experiment_id"]).exists():
        raise ValidationError(f"Experiment record already exists: {plan['experiment_id']}")
    write_record(root, plan)


def bind_arena_run(
    root: Path,
    experiment_id: str,
    source_run_id: int,
    source_run_attempt: int,
    commit_sha: str,
) -> None:
    """Bind a planned Experiment to the one manually dispatched AI Arena attempt."""

    record = validate_record(_load_json(_record_path(root, experiment_id)))
    binding = {
        "workflow_name": "AI Arena",
        "source_run_id": source_run_id,
        "source_run_attempt": source_run_attempt,
        "commit_sha": commit_sha,
    }
    _validate_run_binding(binding, record["frozen_conditions"])
    existing_binding = record.get("run_binding")
    if existing_binding is not None:
        if existing_binding == binding:
            return
        raise ValidationError("Experiment is already bound to a different AI Arena Workflow attempt")
    if record["status"] != "planned":
        raise ValidationError("only planned records can bind an AI Arena Workflow attempt")
    record["status"] = "in_progress"
    record["run_binding"] = binding
    write_record(root, record)


def validate_bound_arena_receipt(
    root: Path, experiment_id: str, receipt: dict[str, Any]
) -> None:
    """Ensure a planned receipt exactly matches its immutable persisted binding."""

    receipt = validate_arena_receipt(receipt)
    if receipt["experiment"]["tracking_state"] != "planned":
        raise ValidationError("a planned Experiment cannot use an untracked lifecycle receipt")
    if receipt["experiment"]["experiment_id"] != experiment_id:
        raise ValidationError("lifecycle receipt experiment_id does not match the requested Experiment")
    record = validate_record(_load_json(_record_path(root, experiment_id)))
    if record["status"] != "in_progress":
        raise ValidationError("only an in-progress Experiment can collect a planned lifecycle receipt")
    binding = record.get("run_binding")
    if binding is None:
        raise ValidationError("planned Experiment must be bound before its lifecycle receipt can be collected")
    observed_binding = {
        "workflow_name": "AI Arena",
        "source_run_id": receipt["source_run_id"],
        "source_run_attempt": receipt["source_run_attempt"],
        "commit_sha": receipt["commit_sha"],
    }
    if observed_binding != binding:
        raise ValidationError("lifecycle receipt does not match the persisted run_binding")


def validate_arena_completion(root: Path, experiment_id: str, arena: dict[str, Any]) -> None:
    """Verify that merged Arena evidence still matches an active planned Experiment."""

    record = validate_record(_load_json(_record_path(root, experiment_id)))
    if record["status"] != "in_progress":
        raise ValidationError("only an in-progress Experiment can collect a merged Arena result")
    if record["promotion_gate"]["gate_version"] != "phase-1-v1":
        raise ValidationError("Micro Arena compiler supports only the historical phase-1-v1 gate")
    _require_mapping(arena, "merged Arena artifact")
    failed_checks = [
        check["check_id"] for check in _frozen_condition_checks(record, arena) if not check["passed"]
    ]
    if failed_checks:
        raise FrozenConditionsMismatch(
            "merged Arena evidence does not match frozen conditions: " + ", ".join(failed_checks)
        )


def capture_cycle(root: Path, experiment_id: str, value: dict[str, Any]) -> None:
    """Append one measured generation, training, or interim-evaluation cycle."""

    record = validate_record(_load_json(_record_path(root, experiment_id)))
    if record["status"] not in {"planned", "in_progress"}:
        raise ValidationError("only planned or in-progress records can capture a pipeline cycle")
    cycle = _capture_cycle_input(value)
    if cycle["cycle_id"] in {existing["cycle_id"] for existing in record["pipeline"]["cycles"]}:
        raise ValidationError(f"duplicate pipeline cycle_id: {cycle['cycle_id']}")
    captured_sources = list(cycle.get("data_sources", []))
    _append_data_sources(record, captured_sources)
    source_roles = {source["source_id"]: source["role"] for source in record["data_sources"]}
    declared_source_ids = list(cycle.get("source_ids", []))
    source_ids = [*declared_source_ids, *[source["source_id"] for source in captured_sources]]
    if len(source_ids) != len(set(source_ids)):
        raise ValidationError("cycle capture.source_ids must not repeat a data source")
    for source_id in source_ids:
        if source_id not in source_roles:
            raise ValidationError(f"cycle capture references unknown data source: {source_id}")

    training_source_ids = list(record["pipeline"].get("training_source_ids", []))
    for source_id in source_ids:
        if source_roles[source_id] in {"self_play_training", "targeted_human_example"}:
            if source_id not in training_source_ids:
                training_source_ids.append(source_id)
        elif declared_source_ids:
            raise ValidationError("cycle capture.source_ids may only name training data sources")

    record["status"] = "in_progress"
    record["pipeline"]["training_source_ids"] = training_source_ids
    record["pipeline"]["cycles"].append(
        {
            "cycle_id": cycle["cycle_id"],
            "started_at": cycle["started_at"],
            "ended_at": cycle["ended_at"],
            "source_ids": source_ids,
            "data_volume": cycle["data_volume"],
            "elapsed_seconds": cycle["elapsed_seconds"],
            "diagnostics": cycle["diagnostics"],
            "interim_result": cycle["interim_result"],
            "identity": cycle["identity"],
            "raw_artifact_references": cycle["raw_evidence"],
        }
    )
    for evidence in cycle["raw_evidence"]:
        record["raw_evidence"] = _append_unique_by_key(record["raw_evidence"], evidence, "reference")
    write_record(root, record)


def complete_arena(
    root: Path,
    experiment_id: str,
    arena: dict[str, Any],
    recorded_at: str,
    arena_started_at: str,
    pipeline_ended_at: str,
    raw_artifact_reference: str,
) -> None:
    """Close a fresh Experiment using runner-derived timings rather than transcription."""

    record = validate_record(_load_json(_record_path(root, experiment_id)))
    started_at = _parse_timestamp(record["pipeline"]["started_at"], "pipeline.started_at")
    arena_started = _parse_timestamp(arena_started_at, "arena_started_at")
    ended_at = _parse_timestamp(pipeline_ended_at, "pipeline_ended_at")
    if arena_started < started_at or ended_at < arena_started:
        raise ValidationError("Arena timestamps must fall within the Experiment chronology")
    candidate_pipeline_elapsed_seconds = sum(
        cycle["elapsed_seconds"] for cycle in record["pipeline"]["cycles"]
    )
    final_evaluation_elapsed_seconds = (ended_at - arena_started).total_seconds()
    total_experiment_elapsed_seconds = (ended_at - started_at).total_seconds()
    compile_merged_arena(
        root,
        experiment_id,
        arena,
        recorded_at,
        arena_started_at,
        pipeline_ended_at,
        candidate_pipeline_elapsed_seconds,
        final_evaluation_elapsed_seconds,
        total_experiment_elapsed_seconds,
        raw_artifact_reference,
    )


def invalidate_experiment(root: Path, experiment_id: str, reason: str) -> None:
    """Close an unfinished Experiment when its measured path cannot continue."""

    record = validate_record(_load_json(_record_path(root, experiment_id)))
    if record["status"] not in {"planned", "in_progress"}:
        raise ValidationError("only planned or in-progress records can be invalidated")
    record["status"] = "invalidated"
    record["invalidation_reason"] = _require_string(reason, "invalidation_reason")
    write_record(root, record)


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


def _frozen_condition_checks(record: dict[str, Any], arena: dict[str, Any]) -> list[dict[str, Any]]:
    conditions = record["frozen_conditions"]
    expected_fixture = f"{arena.get('arena_suite_version')}:{arena.get('preset')}:{arena.get('seed_base')}"
    challenger = conditions["challenger"]
    handwritten = conditions["handwritten_evaluator"]
    expected_execution = conditions["execution"]
    observed_execution = arena.get("execution_provenance")
    if not isinstance(observed_execution, dict):
        observed_execution = {}
    observed_code_revision = arena.get("code_revision")
    comparisons = (
        ("matching_code_revision", observed_code_revision not in {None, "", "unknown", "not_recorded"} and conditions["code_revision"] == observed_code_revision, "Arena code revision is recorded and matches frozen conditions."),
        ("matching_rules_version", conditions["rules_version"] == arena.get("rules_version"), "Arena rules_version matches frozen conditions."),
        ("matching_fixture_seed", conditions["fixture_or_seed_source"] == expected_fixture, "Arena fixture and seed provenance match frozen conditions."),
        ("matching_challenger_kind", challenger["kind"] == str(arena.get("challenger_evaluator", "not_recorded")), "Challenger AI kind matches frozen conditions."),
        ("matching_challenger_identifier", challenger["identifier"] == str(arena.get("challenger_profile", "not_recorded")), "Challenger AI identifier matches frozen conditions."),
        ("matching_checkpoint", challenger["model_or_checkpoint"] == str(arena.get("checkpoint_source") or "not_recorded"), "Challenger checkpoint matches frozen conditions."),
        ("matching_challenger_configuration", challenger["configuration"] == _canonical_json(arena.get("challenger_settings", {})), "Challenger configuration matches frozen conditions."),
        ("matching_handwritten_identifier", handwritten["identifier"] == str(arena.get("champion_profile", "not_recorded")), "Handwritten evaluator identifier matches frozen conditions."),
        ("matching_handwritten_configuration", handwritten["configuration"] == _canonical_json(arena.get("champion_settings", {})), "Handwritten evaluator configuration matches frozen conditions."),
        ("matching_execution_runner_type", expected_execution["runner_type"] == observed_execution.get("runner_type"), "Arena runner type matches frozen conditions."),
        ("matching_execution_hardware", expected_execution["hardware"] == observed_execution.get("hardware"), "Arena hardware matches frozen conditions."),
        ("matching_execution_worker_count", expected_execution["worker_count"] == observed_execution.get("worker_count"), "Arena worker count matches frozen conditions."),
        ("matching_champion_decision_time_budget", expected_execution["decision_time_budget_ms"] == observed_execution.get("champion_decision_time_budget_ms"), "Arena Handwritten evaluator decision-time budget matches frozen conditions."),
        ("matching_challenger_decision_time_budget", expected_execution["decision_time_budget_ms"] == observed_execution.get("challenger_decision_time_budget_ms"), "Arena Challenger AI decision-time budget matches frozen conditions."),
    )
    return [
        {"check_id": check_id, "passed": passed, "detail": detail}
        for check_id, passed, detail in comparisons
    ]


def _assessment_check(check_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"check_id": check_id, "passed": passed, "detail": detail}


def _number(value: Any) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return float(value)


def _required_number(snapshot: dict[str, Any], key: str) -> float | None:
    value = _number(snapshot.get(key))
    return value if value is not None and value >= 0 else None


def _assess_promotion_eligibility(
    record: dict[str, Any],
    arena: dict[str, Any],
    resolved_games: int,
    challenger_wins: int,
    terminal_draws: int,
    unresolved_games: int,
    total_experiment_elapsed_seconds: float,
) -> dict[str, Any]:
    """Assess the frozen Arena facts without discarding a diagnostic result."""

    snapshot = record["promotion_gate"]["snapshot"]
    checks = _frozen_condition_checks(record, arena)
    execution = arena.get("execution_provenance")
    if not isinstance(execution, dict):
        checks.append(_assessment_check("execution_provenance", False, "Arena execution provenance is missing."))
    else:
        frozen_execution = record["frozen_conditions"]["execution"]
        for key, label in (("runner_type", "runner type"), ("hardware", "hardware"), ("worker_count", "worker count")):
            observed = execution.get(key)
            expected = frozen_execution[key]
            checks.append(
                _assessment_check(
                    f"matching_{key}",
                    observed == expected,
                    f"Observed {label} {'matches' if observed == expected else 'does not match'} frozen conditions.",
                )
            )
        for key in ("required_runner_type", "required_hardware", "required_worker_count"):
            required = snapshot.get(key)
            observed = execution.get(key.removeprefix("required_"))
            checks.append(
                _assessment_check(
                    key,
                    required is not None and observed == required,
                    f"Observed {key.removeprefix('required_').replace('_', ' ')} {'matches' if required is not None and observed == required else 'does not match or is missing from'} the declared Promotion gate.",
                )
            )

        champion_budget = _number(execution.get("champion_decision_time_budget_ms"))
        challenger_budget = _number(execution.get("challenger_decision_time_budget_ms"))
        frozen_budget = _number(frozen_execution["decision_time_budget_ms"])
        checks.append(
            _assessment_check(
                "equal_decision_time_budgets",
                snapshot.get("require_equal_decision_time_budgets") is True
                and champion_budget is not None
                and challenger_budget is not None
                and champion_budget == challenger_budget == frozen_budget,
                "Handwritten evaluator and Challenger AI decision-time budgets are equal and match frozen conditions.",
            )
        )
        champion_max = _number(arena.get("champion_search", {}).get("max_decision_ms"))
        challenger_max = _number(arena.get("challenger_search", {}).get("max_decision_ms"))
        checks.append(
            _assessment_check(
                "observed_decision_time_limits",
                snapshot.get("require_observed_decision_time_within_budget") is True
                and champion_max is not None
                and challenger_max is not None
                and champion_budget is not None
                and challenger_budget is not None
                and champion_max <= champion_budget
                and challenger_max <= challenger_budget,
                "Observed decision times are present and do not exceed the declared budgets.",
            )
        )
        unit_limit = _number(execution.get("unit_time_limit_ms"))
        required_unit_limit = _required_number(snapshot, "required_unit_time_limit_ms")
        checks.append(
            _assessment_check(
                "unit_time_limit",
                unit_limit is not None and required_unit_limit is not None and unit_limit == required_unit_limit,
                "Observed unit time limit matches the declared Promotion gate.",
            )
        )

    maximum_pipeline = _required_number(snapshot, "maximum_pipeline_elapsed_seconds")
    checks.append(
        _assessment_check(
            "pipeline_time_limit",
            maximum_pipeline is not None and total_experiment_elapsed_seconds <= maximum_pipeline,
            "Recorded Experiment duration does not exceed the declared pipeline time limit.",
        )
    )

    games_played = _number(arena.get("games_played"))
    counted_games = challenger_wins + _arena_count(arena.get("counts"), "champion") + terminal_draws + unresolved_games
    checks.append(
        _assessment_check(
            "complete_game_coverage",
            games_played is not None and counted_games == games_played,
            "Merged outcome accounting covers every declared Arena game.",
        )
    )
    group_outcomes = arena.get("challenger_faction_counts")
    required_groups = snapshot.get("required_challenger_groups")
    groups_complete = isinstance(group_outcomes, dict) and isinstance(required_groups, list) and bool(required_groups)
    if groups_complete:
        for group in required_groups:
            row = group_outcomes.get(group) if isinstance(group, str) else None
            groups_complete = isinstance(row, dict) and sum(_arena_count(row, key) for key in ("challenger", "champion", "draw", "unresolved")) > 0
            if not groups_complete:
                break
    checks.append(
        _assessment_check("complete_group_coverage", groups_complete, "Each declared Challenger AI group has Arena coverage.")
    )

    source_roles = {source["source_id"]: source["role"] for source in record["data_sources"]}
    training_source_ids = record["pipeline"].get("training_source_ids")
    training_lineage_declared = training_source_ids is not None
    if training_source_ids is None:
        training_source_ids = []
    training_sources_known = all(source_id in source_roles for source_id in training_source_ids)
    evaluation_in_training = [
        source_id for source_id in training_source_ids
        if source_roles.get(source_id) in {"familiar_evaluation", "unfamiliar_evaluation"}
    ]
    checks.append(
        _assessment_check(
            "training_data_lineage",
            training_lineage_declared and training_sources_known and not evaluation_in_training,
            "Training source identifiers are recorded and exclude familiar and unfamiliar evaluation sources.",
        )
    )
    checks.append(
        _assessment_check("required_raw_evidence", bool(record["raw_evidence"]), "Raw Arena evidence is linked from the Experiment record."))

    integrity_passed = all(check["passed"] for check in checks)
    if "backfill" in record:
        checks.append(
            _assessment_check(
                "retrospective_backfill",
                False,
                "Retrospective Backfill evidence is diagnostic and cannot satisfy the planned-measurement Promotion gate.",
            )
        )
        integrity_passed = False
    blocking_reasons = [check["detail"] for check in checks if not check["passed"]]
    resolution_rate = resolved_games / games_played if games_played else 0.0
    challenger_resolved_win_rate = challenger_wins / resolved_games if resolved_games else 0.0
    minimum_resolution = _required_number(snapshot, "minimum_resolution_rate")
    minimum_win_rate = _required_number(snapshot, "minimum_challenger_resolved_win_rate")
    outcome_checks = [
        _assessment_check(
            "minimum_resolution_rate",
            minimum_resolution is not None and resolution_rate >= minimum_resolution,
            "Resolved-game rate meets the declared Promotion gate.",
        ),
        _assessment_check(
            "minimum_challenger_resolved_win_rate",
            minimum_win_rate is not None and challenger_resolved_win_rate >= minimum_win_rate,
            "Challenger AI Resolved-game win rate meets the declared Promotion gate.",
        ),
    ]
    return {
        "eligible": integrity_passed,
        "checks": checks,
        "outcome_checks": outcome_checks,
        "blocking_reasons": blocking_reasons,
    }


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
    if record["promotion_gate"]["gate_version"] != "phase-1-v1":
        raise ValidationError("Micro Arena compiler supports only the historical phase-1-v1 gate")
    _require_mapping(arena, "merged Arena artifact")
    for field in ("arena_suite_version", "preset", "seed_base", "rules_version"):
        if field not in arena:
            raise ValidationError(f"merged Arena artifact is missing {field}")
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
    _append_data_sources(
        record, [{"source_id": source_id, "role": "familiar_evaluation"}]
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
        "source_ids": [source_id],
        "data_volume": {
            "games": int(arena.get("games_played", 0)),
            "matched_pairs": int(arena.get("pairs_played", 0)),
            "generation_shards": int(arena.get("generation_shards", 0)),
        },
        "elapsed_seconds": final_evaluation_elapsed_seconds,
        "diagnostics": {"resolved_games": resolved_games, "unresolved_games": unresolved_games},
        "interim_result": "Merged Arena evaluation completed.",
        "identity": {
            "code_revision": str(arena.get("code_revision") or "not_recorded"),
            "model_or_checkpoint": str(arena.get("checkpoint_source") or "not_recorded"),
        },
        "raw_artifact_references": [
            {"reference": raw_artifact_reference, "description": "Merged Arena result"}
        ],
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
    assessment = _assess_promotion_eligibility(
        record,
        arena,
        resolved_games,
        challenger_wins,
        terminal_draws,
        unresolved_games,
        total_experiment_elapsed_seconds,
    )
    record["promotion_gate"]["eligibility_assessment"] = assessment
    if not assessment["eligible"]:
        record["promotion_gate"]["state"] = "diagnostic_only"
    elif all(check["passed"] for check in assessment["outcome_checks"]):
        record["promotion_gate"]["state"] = "eligible_pass"
    else:
        record["promotion_gate"]["state"] = "eligible_fail"
    record["strongest_result"] = (
        f"{challenger_wins} Challenger AI wins, {handwritten_wins} Handwritten evaluator wins, "
        f"and {terminal_draws} terminal draws across {resolved_games} Resolved games."
    )
    write_record(root, record)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in (
        "write",
        "validate",
        "amend",
        "rebuild",
        "start",
        "bind-arena-run",
        "validate-arena-receipt",
        "validate-arena-completion",
        "capture-cycle",
        "compile-arena",
        "complete-arena",
        "invalidate",
    ):
        subparsers.add_parser(name)

    pools = subparsers.add_parser("check-pools")
    pools.add_argument("--record", required=True, type=Path)
    pools.add_argument("--registry", required=True, type=Path)
    pools.add_argument("--purpose", required=True, choices=EVALUATION_POOLS)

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

    start = subparsers.choices["start"]
    start.add_argument("--root", required=True, type=Path)
    start.add_argument("--plan", required=True, type=Path)

    bind_arena = subparsers.choices["bind-arena-run"]
    bind_arena.add_argument("--root", required=True, type=Path)
    bind_arena.add_argument("--experiment-id", required=True)
    bind_arena.add_argument("--source-run-id", required=True, type=int)
    bind_arena.add_argument("--source-run-attempt", required=True, type=int)
    bind_arena.add_argument("--commit-sha", required=True)

    validate_receipt = subparsers.choices["validate-arena-receipt"]
    validate_receipt.add_argument("--receipt", required=True, type=Path)
    validate_receipt.add_argument("--root", type=Path)
    validate_receipt.add_argument("--experiment-id")

    validate_completion = subparsers.choices["validate-arena-completion"]
    validate_completion.add_argument("--root", required=True, type=Path)
    validate_completion.add_argument("--experiment-id", required=True)
    validate_completion.add_argument("--arena", required=True, type=Path)

    capture = subparsers.choices["capture-cycle"]
    capture.add_argument("--root", required=True, type=Path)
    capture.add_argument("--experiment-id", required=True)
    capture.add_argument("--cycle", required=True, type=Path)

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

    complete = subparsers.choices["complete-arena"]
    complete.add_argument("--root", required=True, type=Path)
    complete.add_argument("--experiment-id", required=True)
    complete.add_argument("--arena", required=True, type=Path)
    complete.add_argument("--recorded-at", required=True)
    complete.add_argument("--arena-started-at", required=True)
    complete.add_argument("--pipeline-ended-at", required=True)
    complete.add_argument("--raw-artifact-reference", required=True)

    invalidate = subparsers.choices["invalidate"]
    invalidate.add_argument("--root", required=True, type=Path)
    invalidate.add_argument("--experiment-id", required=True)
    invalidate.add_argument("--reason", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.command == "validate":
            validate_record(_load_json(args.record))
        elif args.command == "check-pools":
            check_pools(_load_json(args.record), _load_json(args.registry), args.purpose)
        elif args.command == "write":
            write_record(args.root, _load_json(args.record))
        elif args.command == "amend":
            append_amendment(args.root, args.experiment_id, _load_json(args.amendment))
        elif args.command == "start":
            start_experiment(args.root, _load_json(args.plan))
        elif args.command == "bind-arena-run":
            bind_arena_run(
                args.root,
                args.experiment_id,
                args.source_run_id,
                args.source_run_attempt,
                args.commit_sha,
            )
        elif args.command == "validate-arena-receipt":
            if (args.root is None) != (args.experiment_id is None):
                raise ValidationError("--root and --experiment-id must be supplied together")
            receipt = _load_json(args.receipt)
            if args.root is None:
                validate_arena_receipt(receipt)
            else:
                validate_bound_arena_receipt(args.root, args.experiment_id, receipt)
        elif args.command == "validate-arena-completion":
            validate_arena_completion(args.root, args.experiment_id, _load_json(args.arena))
        elif args.command == "capture-cycle":
            capture_cycle(args.root, args.experiment_id, _load_json(args.cycle))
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
        elif args.command == "complete-arena":
            complete_arena(
                args.root,
                args.experiment_id,
                _load_json(args.arena),
                args.recorded_at,
                args.arena_started_at,
                args.pipeline_ended_at,
                args.raw_artifact_reference,
            )
        elif args.command == "invalidate":
            invalidate_experiment(args.root, args.experiment_id, args.reason)
        else:
            rebuild(args.root)
    except FrozenConditionsMismatch as error:
        print(f"Experiment record validation failed: {error}", file=sys.stderr)
        return 2
    except ValidationError as error:
        print(f"Experiment record validation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
