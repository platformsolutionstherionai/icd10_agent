"""Pydantic v2 response models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ICD10Match(BaseModel):
    """A single ICD-10 code match."""
    code: str
    description: str
    match_reason: str
    confidence: float = Field(ge=0.0, le=1.0)


class DiagnosisResult(BaseModel):
    """Result for a single diagnosis input."""
    diagnosis_id: str
    input_description: str
    matches: list[ICD10Match]
    error: str | None = None


class CodeResponse(BaseModel):
    """Response for POST /api/v1/code."""
    transaction_id: str
    llm_provider: str
    llm_model: str | None
    results: list[DiagnosisResult]
    total_elapsed_ms: int


class HealthResponse(BaseModel):
    """Response for GET /health and /ready."""
    status: str
    neo4j_connected: bool = False
    codes_loaded: int = 0
    llm_provider: str = ""


class ErrorResponse(BaseModel):
    """Standard error response."""
    error_code: str
    message: str
    transaction_id: str | None = None
