from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator


Severity = Literal["NONE", "LOW", "MEDIUM", "HIGH"]
Action = Literal["NO ACTION", "REVIEW", "UPDATE"]


class Regulation(BaseModel):
    regulation_id: str
    title: str
    source: Literal["federal_register", "regulations_gov"] = "federal_register"
    publication_date: str
    agency_names: list[str]
    document_type: str
    regulation_text: str
    abstract: str | None = None
    html_url: HttpUrl | str | None = None

    @field_validator("title", "publication_date", "document_type", "regulation_text")
    @classmethod
    def require_non_empty_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("field must be non-empty")
        return value


class Policy(BaseModel):
    policy_id: str
    title: str
    owner: str | None = None
    domain_tags: list[str]
    last_reviewed: str | None = None
    full_text: str

    @field_validator("policy_id", "title", "full_text")
    @classmethod
    def require_non_empty_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("field must be non-empty")
        return value


class GoldLabel(BaseModel):
    impact_severity: Severity
    action_required: Action
    confidence_target: float = Field(ge=0.0, le=1.0)
    rationale: str

    @field_validator("rationale")
    @classmethod
    def require_non_empty_rationale(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("rationale must be non-empty")
        return value


class DatasetExample(BaseModel):
    example_id: str
    regulation: Regulation
    policy: Policy
    gold: GoldLabel

    @field_validator("example_id")
    @classmethod
    def require_example_id(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("example_id must be non-empty")
        return value
