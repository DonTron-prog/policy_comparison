from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

Severity = Literal["NONE", "LOW", "MEDIUM", "HIGH"]
Action = Literal["NO ACTION", "REVIEW", "UPDATE"]
PAIR = {"NONE": "NO ACTION", "LOW": "REVIEW", "MEDIUM": "UPDATE", "HIGH": "UPDATE"}
SCHEMA_VERSION = "policy-impact-schema/v2"
SCORE_VERSION = "policy-impact-score/v2"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Regulation(StrictModel):
    regulation_id: str
    title: str
    source: Literal["synthetic", "federal_register", "regulations_gov"]
    status: str
    publication_date: str
    effective_date: str
    agency_names: list[str]
    document_type: str
    applies_to: str
    regulation_text: str

    @field_validator("regulation_id", "title", "status", "publication_date", "effective_date", "document_type", "applies_to", "regulation_text")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must be non-empty")
        return value


class Policy(StrictModel):
    policy_id: str
    title: str
    owner: str
    domain_tags: list[str]
    last_reviewed: str
    full_text: str

    @field_validator("policy_id", "title", "owner", "last_reviewed", "full_text")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must be non-empty")
        return value


class GoldLabel(StrictModel):
    impact_severity: Severity
    action_required: Action
    rationale: str
    regulation_evidence: list[str]
    policy_evidence: list[str]
    absence_note: str | None

    @model_validator(mode="after")
    def valid_pair(self) -> "GoldLabel":
        if PAIR[self.impact_severity] != self.action_required:
            raise ValueError("unsupported severity/action pair")
        if not self.rationale.strip() or not self.regulation_evidence or not self.policy_evidence:
            raise ValueError("gold evidence and rationale must be non-empty")
        return self


class InputExample(StrictModel):
    example_id: str
    dataset_version: Literal["2"]
    domain: Literal["retention", "breach", "access", "ai"]
    regulation: Regulation
    policy: Policy

    @field_validator("example_id")
    @classmethod
    def opaque_id(cls, value: str) -> str:
        if len(value) != 35 or not value.startswith("ex-"):
            raise ValueError("example_id must be an opaque v2 identifier")
        return value


class DatasetExample(InputExample):
    gold: GoldLabel


class Prediction(StrictModel):
    example_id: str
    impact_severity: Severity
    action_required: Action

    @model_validator(mode="after")
    def valid_pair(self) -> "Prediction":
        if PAIR[self.impact_severity] != self.action_required:
            raise ValueError("unsupported severity/action pair")
        return self


class RowProvenance(StrictModel):
    example_id: str
    source: Literal["primary", "repair", "cache", "fallback", "debug"]
    cache_key: str | None
    error: str | None


class RunManifest(StrictModel):
    schema_version: Literal["policy-impact-schema/v2"]
    score_version: Literal["policy-impact-score/v2"]
    prompt_version: str
    run_id: str
    started_at: str
    completed_at: str
    status: Literal["completed", "failed"]
    mode: Literal["llm", "no-llm"]
    input_path: str
    output_path: str
    input_hash: str
    output_hash: str
    input_count: int
    output_count: int
    input_ids: list[str]
    output_ids: list[str]
    endpoint: str
    deployment: str
    api_version: str
    preflight_success: bool
    cache_enabled: bool
    primary_calls: int
    repair_calls: int
    primary_rows: int
    repair_rows: int
    cache_rows: int
    fallback_rows: int
    debug_rows: int
    llm_derived_rows: int
    llm_derived_fraction: float
    reportable: bool
    reportability_reason: str
    rows: list[RowProvenance]
    errors: list[str]

    @field_validator("llm_derived_fraction")
    @classmethod
    def bounded_fraction(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("llm_derived_fraction must be finite and in [0, 1]")
        return value


def canonical_json(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical_records_hash(records: list[Any]) -> str:
    return sha256_text("".join(canonical_json(record) + "\n" for record in records))


def load_jsonl(path: Path, model: type[BaseModel], *, reject_blank: bool = True) -> list[Any]:
    records = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                if reject_blank:
                    raise ValueError(f"blank line at {path}:{number}")
                continue
            try:
                records.append(model.model_validate_json(line))
            except Exception as exc:
                raise ValueError(f"invalid record at {path}:{number}: {exc}") from exc
    if not records:
        raise ValueError(f"no records in {path}")
    return records


def strip_gold(example: DatasetExample) -> InputExample:
    return InputExample.model_validate(example.model_dump(exclude={"gold"}))
