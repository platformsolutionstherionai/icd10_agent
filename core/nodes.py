"""Four-node LangGraph pipeline for ICD-10 code mapping.

Pipeline: extraction → retrieval → reasoning → validation
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from core.state import (
    AgentState,
    MedicalEntity,
    ReasoningResult,
    RetrievalHit,
    ValidatedMatch,
)
from db import queries

logger = logging.getLogger(__name__)

# ── Prompt templates ──

EXTRACTION_SYSTEM = """\
You are a medical NLP extraction engine.
Given a free-text clinical description, extract every distinct medical condition or diagnosis mentioned.
Return ONLY a JSON array of objects, each with:
  - "id": a unique short identifier (e.g. "e1", "e2")
  - "original_text": the exact phrase from the input
  - "normalized_term": a clinically normalized version of the term

Example output:
[{"id": "e1", "original_text": "high blood pressure", "normalized_term": "hypertension"},
 {"id": "e2", "original_text": "type 2 diabetes", "normalized_term": "type 2 diabetes mellitus"}]

Rules:
- Extract ALL conditions, even if mentioned casually.
- Do NOT add conditions not mentioned in the input.
- Return raw JSON only, no markdown fences, no explanation.
"""

REASONING_SYSTEM = """\
You are a clinical coding expert. For each medical entity and its candidate ICD-10 codes
(retrieved from a knowledge graph), select the BEST matching code.

You will receive a JSON object with:
- "entity": the medical entity (id, original_text, normalized_term)
- "candidates": list of ICD-10 candidates (code, short_description, long_description)

Return ONLY a JSON array with exactly ONE object containing:
  - "entity_id": the entity id
  - "code": the best matching ICD-10 code (e.g. "I10") — MUST be copied exactly from the candidates list
  - "description": the official ICD-10 description from the candidates list
  - "confidence": float 0.0-1.0 indicating match confidence
  - "match_reason": a brief explanation of why this code matches

Rules:
- You MUST select exactly one code from the provided candidates list. Never invent codes.
- Always pick the MOST SPECIFIC code that matches the entity's meaning.
- Read the long_description carefully — it contains the full clinical meaning.
- If the entity describes a general condition (e.g. "hypertension"), pick the code for the unspecified/general form.
- If multiple candidates are relevant, pick the one whose description most closely matches the entity text.
- Set confidence >= 0.7 if the candidate clearly matches the entity meaning.
- Set confidence 0.4-0.7 if the match is reasonable but not exact.
- Set confidence < 0.3 ONLY if no candidate is even remotely related.
- Return raw JSON only, no markdown fences.
"""


def _parse_json(text: str) -> Any:
    """Parse JSON from LLM output, stripping markdown fences if present."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


# ── Node 1: Extraction ──

def make_extraction_node(llm: BaseChatModel):
    """Create the extraction node that parses input into medical entities."""

    def extraction_node(state: AgentState) -> dict:
        logger.info(
            "extraction_node: parsing input",
            extra={"transaction_id": state["transaction_id"]},
        )
        raw = state["raw_input"]

        response = llm.invoke([
            SystemMessage(content=EXTRACTION_SYSTEM),
            HumanMessage(content=raw),
        ])

        try:
            parsed = _parse_json(response.content)
            entities: list[MedicalEntity] = [
                MedicalEntity(
                    id=e["id"],
                    original_text=e["original_text"],
                    normalized_term=e["normalized_term"],
                )
                for e in parsed
            ]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            logger.error("extraction_node: failed to parse LLM output: %s", exc)
            return {"entities": [], "error": f"Extraction parse error: {exc}"}

        logger.info(
            "extraction_node: extracted %d entities", len(entities),
            extra={"transaction_id": state["transaction_id"]},
        )
        return {"entities": entities}

    return extraction_node


# ── Node 2: Retrieval ──

def retrieval_node(state: AgentState) -> dict:
    """Query Neo4j for ICD-10 candidates for each extracted entity."""
    logger.info(
        "retrieval_node: retrieving candidates for %d entities",
        len(state["entities"]),
        extra={"transaction_id": state["transaction_id"]},
    )

    if state.get("error"):
        return {"retrieval_hits": [], "kg_pool": {}}

    all_hits: list[RetrievalHit] = []
    kg_pool: dict[str, Any] = {}

    for entity in state["entities"]:
        term = entity["normalized_term"]

        # Strategy 1: search_by_description (AND first, then OR fallback)
        results = queries.search_by_description(term, limit=8)
        logger.info(
            "retrieval_node: search_by_description(%r) -> %d hits",
            term, len(results),
            extra={"transaction_id": state["transaction_id"]},
        )

        # Strategy 2: also try original_text if different
        if not results and entity["original_text"].lower() != term.lower():
            results = queries.search_by_description(entity["original_text"], limit=8)
            logger.info(
                "retrieval_node: fallback search_by_description(%r) -> %d hits",
                entity["original_text"], len(results),
                extra={"transaction_id": state["transaction_id"]},
            )

        for r in results:
            code = r["code"]
            hit = RetrievalHit(
                code=code,
                short_description=r.get("short_description", ""),
                long_description=r.get("long_description", ""),
                chapter=r.get("chapter", ""),
                category=r.get("category", ""),
                score=r.get("score", 0.0),
                source_entity_id=entity["id"],
            )
            all_hits.append(hit)
            kg_pool[code] = r

        # Strategy 3: category search if the term looks like a code prefix
        prefix_match = re.match(r"^([A-Z]\d{2})", term.upper().replace(".", ""))
        if prefix_match:
            cat_results = queries.search_by_category(prefix_match.group(1), limit=5)
            for r in cat_results:
                code = r["code"]
                if code not in kg_pool:
                    hit = RetrievalHit(
                        code=code,
                        short_description=r.get("short_description", ""),
                        long_description=r.get("long_description", ""),
                        chapter=r.get("chapter", ""),
                        category=r.get("category", ""),
                        score=r.get("score", 0.0),
                        source_entity_id=entity["id"],
                    )
                    all_hits.append(hit)
                    kg_pool[code] = r

    logger.info(
        "retrieval_node: found %d total hits, %d unique codes",
        len(all_hits), len(kg_pool),
        extra={"transaction_id": state["transaction_id"]},
    )
    return {"retrieval_hits": all_hits, "kg_pool": kg_pool}


# ── Node 3: Reasoning ──

def make_reasoning_node(llm: BaseChatModel):
    """Create the reasoning node that uses the LLM to match entities to codes."""

    def reasoning_node(state: AgentState) -> dict:
        logger.info(
            "reasoning_node: reasoning over %d entities",
            len(state["entities"]),
            extra={"transaction_id": state["transaction_id"]},
        )

        if state.get("error"):
            return {"reasoning_results": []}

        all_results: list[ReasoningResult] = []

        # Group retrieval hits by entity
        hits_by_entity: dict[str, list[RetrievalHit]] = {}
        for hit in state["retrieval_hits"]:
            hits_by_entity.setdefault(hit["source_entity_id"], []).append(hit)

        for entity in state["entities"]:
            candidates = hits_by_entity.get(entity["id"], [])
            if not candidates:
                all_results.append(ReasoningResult(
                    entity_id=entity["id"],
                    code="NOT_FOUND",
                    description="No candidates found in knowledge graph",
                    confidence=0.0,
                    match_reason="No ICD-10 candidates retrieved from the knowledge graph for this entity.",
                ))
                continue

            # Build the prompt payload
            candidate_data = [
                {
                    "code": c["code"],
                    "short_description": c["short_description"],
                    "long_description": c["long_description"],
                }
                for c in candidates
            ]
            payload = {
                "entity": {
                    "id": entity["id"],
                    "original_text": entity["original_text"],
                    "normalized_term": entity["normalized_term"],
                },
                "candidates": candidate_data,
            }

            response = llm.invoke([
                SystemMessage(content=REASONING_SYSTEM),
                HumanMessage(content=json.dumps(payload)),
            ])

            try:
                parsed = _parse_json(response.content)
                if isinstance(parsed, dict):
                    parsed = [parsed]
                for r in parsed:
                    code = r.get("code") or "NOT_FOUND"
                    all_results.append(ReasoningResult(
                        entity_id=r.get("entity_id", entity["id"]),
                        code=code,
                        description=r.get("description", ""),
                        confidence=float(r.get("confidence", 0.0)),
                        match_reason=r.get("match_reason", ""),
                    ))
            except (json.JSONDecodeError, KeyError, TypeError) as exc:
                logger.error("reasoning_node: failed to parse LLM reasoning: %s", exc)
                all_results.append(ReasoningResult(
                    entity_id=entity["id"],
                    code="NOT_FOUND",
                    description=f"Reasoning parse error: {exc}",
                    confidence=0.0,
                    match_reason="Failed to parse LLM reasoning output.",
                ))

        logger.info(
            "reasoning_node: produced %d reasoning results",
            len(all_results),
            extra={"transaction_id": state["transaction_id"]},
        )
        return {"reasoning_results": all_results}

    return reasoning_node


# ── Node 4: Validation ──

def validation_node(state: AgentState) -> dict:
    """Validate reasoning results against the knowledge graph (anti-hallucination)."""
    logger.info(
        "validation_node: validating %d reasoning results",
        len(state["reasoning_results"]),
        extra={"transaction_id": state["transaction_id"]},
    )

    if state.get("error"):
        return {"validated_results": []}

    kg_pool = state.get("kg_pool", {})
    reasoning = state["reasoning_results"]

    # Build entity lookup
    entity_map = {e["id"]: e for e in state["entities"]}

    # Collect codes that need DB validation
    candidate_codes = [
        r["code"] for r in reasoning
        if r["code"] and r["code"] != "NOT_FOUND"
    ]

    # Batch validate against Neo4j
    if candidate_codes:
        valid_in_db = queries.validate_codes(candidate_codes)
    else:
        valid_in_db = set()

    validated: list[ValidatedMatch] = []
    min_confidence = 0.3

    # Debug: log all reasoning results before validation
    for r in reasoning:
        logger.info(
            "validation_node: PRE-GATE entity=%s code=%s confidence=%.2f reason=%s",
            r["entity_id"], r.get("code", "None"), r.get("confidence", 0.0),
            (r.get("match_reason", "")[:80]),
            extra={"transaction_id": state["transaction_id"]},
        )

    for r in reasoning:
        code = r["code"]

        # Gate 1: Must not be NOT_FOUND or None
        if not code or code == "NOT_FOUND":
            validated.append(ValidatedMatch(
                code="NOT_FOUND",
                description=r.get("description", ""),
                match_reason=r.get("match_reason", "No match found"),
                confidence=0.0,
                entity_id=r["entity_id"],
                entity_text=entity_map.get(r["entity_id"], {}).get("original_text", ""),
            ))
            continue

        # Normalize code (remove dots for comparison)
        code_normalized = code.replace(".", "")

        # Gate 2: Must exist in kg_pool (retrieved during this session)
        if code_normalized not in kg_pool and code not in kg_pool:
            logger.warning(
                "validation_node: code %s not in kg_pool — hallucination blocked",
                code,
                extra={"transaction_id": state["transaction_id"]},
            )
            continue

        # Gate 3: Must exist in Neo4j database
        if code_normalized not in valid_in_db and code not in valid_in_db:
            logger.warning(
                "validation_node: code %s not validated in Neo4j — rejected",
                code,
                extra={"transaction_id": state["transaction_id"]},
            )
            continue

        # Gate 4: Must meet minimum confidence
        if r["confidence"] < min_confidence:
            logger.info(
                "validation_node: code %s confidence %.2f below threshold %.2f",
                code, r["confidence"], min_confidence,
            )
            continue

        entity = entity_map.get(r["entity_id"], {})
        logger.info(
            "validation_node: ACCEPTED code=%s confidence=%.2f for entity=%s",
            code, r["confidence"], r["entity_id"],
            extra={"transaction_id": state["transaction_id"]},
        )
        validated.append(ValidatedMatch(
            code=code,
            description=r["description"],
            match_reason=r["match_reason"],
            confidence=r["confidence"],
            entity_id=r["entity_id"],
            entity_text=entity.get("original_text", ""),
        ))

    # Deduplicate: keep highest confidence per code
    best_by_code: dict[str, ValidatedMatch] = {}
    for v in validated:
        existing = best_by_code.get(v["code"])
        if existing is None or v["confidence"] > existing["confidence"]:
            best_by_code[v["code"]] = v

    final = sorted(best_by_code.values(), key=lambda x: x["confidence"], reverse=True)

    logger.info(
        "validation_node: %d validated results from %d reasoning results",
        len(final), len(reasoning),
        extra={"transaction_id": state["transaction_id"]},
    )
    return {"validated_results": final}
