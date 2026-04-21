"""LangGraph agent state definition for the ICD-10 coding pipeline."""

from __future__ import annotations

from typing import Any, TypedDict


class MedicalEntity(TypedDict):
    """A single medical entity extracted from user input."""
    id: str
    original_text: str
    normalized_term: str


class RetrievalHit(TypedDict):
    """A single ICD-10 candidate returned from Neo4j."""
    code: str
    short_description: str
    long_description: str
    chapter: str
    category: str
    score: float  # text-match relevance 0-1
    source_entity_id: str


class ReasoningResult(TypedDict):
    """LLM reasoning output for a single entity→code pair."""
    entity_id: str
    code: str
    description: str
    confidence: float
    match_reason: str


class ValidatedMatch(TypedDict):
    """Final validated ICD-10 match."""
    code: str
    description: str
    match_reason: str
    confidence: float
    entity_id: str
    entity_text: str


class AgentState(TypedDict):
    """Full state flowing through the 4-node LangGraph pipeline.

    Nodes:
        1. extraction  – populates `entities`
        2. retrieval   – populates `retrieval_hits` and `kg_pool`
        3. reasoning   – populates `reasoning_results`
        4. validation   – populates `validated_results`
    """
    # ── Request metadata ──
    transaction_id: str
    raw_input: str

    # ── Node 1: Extraction ──
    entities: list[MedicalEntity]

    # ── Node 2: Retrieval ──
    retrieval_hits: list[RetrievalHit]
    kg_pool: dict[str, Any]  # code → Neo4j record (ground truth)

    # ── Node 3: Reasoning ──
    reasoning_results: list[ReasoningResult]

    # ── Node 4: Validation ──
    validated_results: list[ValidatedMatch]

    # ── Error tracking ──
    error: str | None
