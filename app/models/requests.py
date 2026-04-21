"""Pydantic v2 request models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class DiagnosisInput(BaseModel):
    """A single diagnosis to code."""
    id: str = Field(default="", description="Optional client-provided ID for this diagnosis")
    description: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="Natural language disease description",
    )


class CodeRequest(BaseModel):
    """Request body for POST /api/v1/code."""
    diagnoses: list[DiagnosisInput] = Field(
        ...,
        min_length=1,
        max_length=25,
        description="List of diagnoses to code (1-25)",
    )
    llm_provider: str | None = Field(
        default=None,
        description="Override the default LLM provider for this request",
    )
    llm_model: str | None = Field(
        default=None,
        description="Override the default LLM model for this request",
    )
