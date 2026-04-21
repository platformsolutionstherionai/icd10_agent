"""Tests for the 4-node LangGraph pipeline."""

from __future__ import annotations

import json

import pytest

from core.nodes import (
    _parse_json,
    make_extraction_node,
    make_reasoning_node,
    retrieval_node,
    validation_node,
)
from core.state import AgentState, MedicalEntity, ReasoningResult, RetrievalHit
from tests.conftest import SAMPLE_CODES, ScriptedLLM


def _base_state(**overrides) -> AgentState:
    defaults: AgentState = {
        "transaction_id": "test-txn-001",
        "raw_input": "",
        "entities": [],
        "retrieval_hits": [],
        "kg_pool": {},
        "reasoning_results": [],
        "validated_results": [],
        "error": None,
    }
    defaults.update(overrides)  # type: ignore[typeddict-item]
    return defaults


# ── _parse_json ──

class TestParseJson:
    def test_plain_json(self):
        assert _parse_json('[{"a": 1}]') == [{"a": 1}]

    def test_markdown_fenced(self):
        text = '```json\n[{"a": 1}]\n```'
        assert _parse_json(text) == [{"a": 1}]

    def test_plain_fenced(self):
        text = '```\n{"x": 2}\n```'
        assert _parse_json(text) == {"x": 2}


# ── Extraction Node ──

class TestExtractionNode:
    def test_single_entity(self):
        llm = ScriptedLLM()
        node = make_extraction_node(llm)
        state = _base_state(raw_input="hypertension")
        result = node(state)
        assert len(result["entities"]) == 1
        assert result["entities"][0]["normalized_term"] == "hypertension"

    def test_extraction_parse_error(self):
        """LLM returns garbage → node returns empty entities + error."""
        class BadLLM:
            def invoke(self, messages, **kw):
                return type("AI", (), {"content": "NOT JSON"})()
        node = make_extraction_node(BadLLM())
        state = _base_state(raw_input="test")
        result = node(state)
        assert result["entities"] == []
        assert "error" in result and result["error"] is not None


# ── Retrieval Node ──

class TestRetrievalNode:
    def test_retrieval_finds_matches(self, mock_kg):
        state = _base_state(
            entities=[
                MedicalEntity(id="e1", original_text="hypertension", normalized_term="hypertension")
            ]
        )
        result = retrieval_node(state)
        assert len(result["retrieval_hits"]) > 0
        codes = [h["code"] for h in result["retrieval_hits"]]
        assert "I10" in codes

    def test_retrieval_no_match(self, mock_kg):
        state = _base_state(
            entities=[
                MedicalEntity(id="e1", original_text="xyzabc", normalized_term="xyzabc")
            ]
        )
        result = retrieval_node(state)
        assert len(result["retrieval_hits"]) == 0

    def test_retrieval_skips_on_error(self, mock_kg):
        state = _base_state(error="prior error", entities=[])
        result = retrieval_node(state)
        assert result["retrieval_hits"] == []

    def test_retrieval_category_prefix(self, mock_kg):
        """If term looks like an ICD code prefix, category search is triggered."""
        state = _base_state(
            entities=[
                MedicalEntity(id="e1", original_text="J18 codes", normalized_term="J18")
            ]
        )
        result = retrieval_node(state)
        codes = [h["code"] for h in result["retrieval_hits"]]
        assert "J189" in codes


# ── Reasoning Node ──

class TestReasoningNode:
    def test_reasoning_with_candidates(self, mock_kg):
        llm = ScriptedLLM()
        node = make_reasoning_node(llm)

        hits = [
            RetrievalHit(
                code="I10", short_description="Essential hypertension",
                long_description="Essential (primary) hypertension",
                chapter="I", category="I10", score=1.0, source_entity_id="e1",
            ),
        ]
        state = _base_state(
            entities=[MedicalEntity(id="e1", original_text="hypertension", normalized_term="hypertension")],
            retrieval_hits=hits,
        )
        result = node(state)
        assert len(result["reasoning_results"]) == 1
        assert result["reasoning_results"][0]["code"] == "I10"

    def test_reasoning_no_candidates(self, mock_kg):
        llm = ScriptedLLM()
        node = make_reasoning_node(llm)
        state = _base_state(
            entities=[MedicalEntity(id="e1", original_text="xyz", normalized_term="xyz")],
            retrieval_hits=[],
        )
        result = node(state)
        assert result["reasoning_results"][0]["code"] == "NOT_FOUND"


# ── Validation Node ──

class TestValidationNode:
    def test_valid_code_passes(self, mock_kg):
        state = _base_state(
            entities=[MedicalEntity(id="e1", original_text="hypertension", normalized_term="hypertension")],
            kg_pool={"I10": SAMPLE_CODES["I10"]},
            reasoning_results=[
                ReasoningResult(entity_id="e1", code="I10", description="Essential hypertension",
                                confidence=0.95, match_reason="Direct match"),
            ],
        )
        result = validation_node(state)
        assert len(result["validated_results"]) == 1
        assert result["validated_results"][0]["code"] == "I10"

    def test_hallucinated_code_blocked(self, mock_kg):
        """Code not in kg_pool is rejected (anti-hallucination)."""
        state = _base_state(
            entities=[MedicalEntity(id="e1", original_text="test", normalized_term="test")],
            kg_pool={"I10": SAMPLE_CODES["I10"]},
            reasoning_results=[
                ReasoningResult(entity_id="e1", code="Z99", description="Fake code",
                                confidence=0.9, match_reason="Hallucinated"),
            ],
        )
        result = validation_node(state)
        # Z99 should be blocked — not in kg_pool
        codes = [v["code"] for v in result["validated_results"]]
        assert "Z99" not in codes

    def test_low_confidence_filtered(self, mock_kg):
        state = _base_state(
            entities=[MedicalEntity(id="e1", original_text="test", normalized_term="test")],
            kg_pool={"I10": SAMPLE_CODES["I10"]},
            reasoning_results=[
                ReasoningResult(entity_id="e1", code="I10", description="Essential hypertension",
                                confidence=0.2, match_reason="Weak match"),
            ],
        )
        result = validation_node(state)
        # Confidence 0.2 < 0.4 threshold → filtered out
        real_codes = [v["code"] for v in result["validated_results"] if v["code"] != "NOT_FOUND"]
        assert len(real_codes) == 0

    def test_not_found_passes_through(self, mock_kg):
        state = _base_state(
            entities=[MedicalEntity(id="e1", original_text="xyz", normalized_term="xyz")],
            kg_pool={},
            reasoning_results=[
                ReasoningResult(entity_id="e1", code="NOT_FOUND", description="No match",
                                confidence=0.0, match_reason="No candidates"),
            ],
        )
        result = validation_node(state)
        assert len(result["validated_results"]) == 1
        assert result["validated_results"][0]["code"] == "NOT_FOUND"

    def test_deduplication_keeps_highest_confidence(self, mock_kg):
        state = _base_state(
            entities=[
                MedicalEntity(id="e1", original_text="htn", normalized_term="hypertension"),
                MedicalEntity(id="e2", original_text="high bp", normalized_term="hypertension"),
            ],
            kg_pool={"I10": SAMPLE_CODES["I10"]},
            reasoning_results=[
                ReasoningResult(entity_id="e1", code="I10", description="Essential hypertension",
                                confidence=0.8, match_reason="Match 1"),
                ReasoningResult(entity_id="e2", code="I10", description="Essential hypertension",
                                confidence=0.95, match_reason="Match 2"),
            ],
        )
        result = validation_node(state)
        assert len(result["validated_results"]) == 1
        assert result["validated_results"][0]["confidence"] == 0.95
