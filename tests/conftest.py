"""Shared pytest fixtures: mock Neo4j, mock LLM, FastAPI test client."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

# ── Sample ICD-10 data (in-memory KG substitute) ──

SAMPLE_CODES: dict[str, dict[str, Any]] = {
    "I10": {
        "code": "I10",
        "short_description": "Essential hypertension",
        "long_description": "Essential (primary) hypertension",
        "chapter": "I",
        "category": "I10",
        "score": 1.0,
    },
    "E119": {
        "code": "E119",
        "short_description": "Type 2 diabetes mellitus",
        "long_description": "Type 2 diabetes mellitus without complications",
        "chapter": "E",
        "category": "E11",
        "score": 1.0,
    },
    "J189": {
        "code": "J189",
        "short_description": "Pneumonia, unspecified",
        "long_description": "Pneumonia, unspecified organism",
        "chapter": "J",
        "category": "J18",
        "score": 1.0,
    },
    "M545": {
        "code": "M545",
        "short_description": "Low back pain",
        "long_description": "Low back pain",
        "chapter": "M",
        "category": "M54",
        "score": 1.0,
    },
    "G43909": {
        "code": "G43909",
        "short_description": "Migraine, unspecified",
        "long_description": "Migraine, unspecified, not intractable, without status migrainosus",
        "chapter": "G",
        "category": "G43",
        "score": 1.0,
    },
}


def _mock_search_by_keywords(keywords, chapter_letter=None, limit=15):
    results = []
    for code_data in SAMPLE_CODES.values():
        desc = code_data["long_description"].lower()
        if all(kw.lower() in desc for kw in keywords):
            results.append(code_data.copy())
    return results[:limit]


def _mock_search_by_category(category, limit=20):
    return [
        v.copy() for v in SAMPLE_CODES.values()
        if v["category"] == category.upper()
    ][:limit]


def _mock_get_code(code):
    normalized = code.upper().replace(".", "")
    return SAMPLE_CODES.get(normalized, None)


def _mock_validate_codes(codes):
    normalized = {c.upper().replace(".", "") for c in codes}
    return normalized & set(SAMPLE_CODES.keys())


def _mock_count_codes():
    return len(SAMPLE_CODES)


def _mock_list_chapters():
    return [
        {"letter": "I", "name": "Diseases of the circulatory system"},
        {"letter": "E", "name": "Endocrine, nutritional and metabolic diseases"},
        {"letter": "J", "name": "Diseases of the respiratory system"},
    ]


@pytest.fixture
def mock_kg(monkeypatch):
    """Patch all db.queries functions with in-memory fakes."""
    import db.queries as q
    monkeypatch.setattr(q, "search_by_keywords", _mock_search_by_keywords)
    monkeypatch.setattr(q, "search_by_category", _mock_search_by_category)
    monkeypatch.setattr(q, "get_code", _mock_get_code)
    monkeypatch.setattr(q, "validate_codes", _mock_validate_codes)
    monkeypatch.setattr(q, "count_codes", _mock_count_codes)
    monkeypatch.setattr(q, "list_chapters", _mock_list_chapters)

    # Mock the Neo4j client singleton so lifespan doesn't fail
    from db.client import Neo4jClient
    mock_client = MagicMock(spec=Neo4jClient)
    mock_client.connected = True
    monkeypatch.setattr(Neo4jClient, "get_instance", lambda: mock_client)


class ScriptedLLM:
    """Fake LLM that returns pre-scripted responses based on message content."""

    def __init__(self, responses: list[str] | None = None):
        self._responses = responses or []
        self._call_count = 0

    def invoke(self, messages, **kwargs):
        """Return a mock AIMessage-like object."""
        # Detect what node is calling based on system message
        system_content = ""
        human_content = ""
        for msg in messages:
            if hasattr(msg, "content"):
                if hasattr(msg, "type"):
                    if msg.type == "system":
                        system_content = msg.content
                    elif msg.type == "human":
                        human_content = msg.content

        if "extraction engine" in system_content.lower():
            # Extraction node — parse the human content for entities
            response_text = json.dumps([
                {"id": "e1", "original_text": human_content, "normalized_term": human_content.lower()}
            ])
        elif "clinical coding expert" in system_content.lower():
            # Reasoning node — pick the first candidate
            try:
                payload = json.loads(human_content)
                candidates = payload.get("candidates", [])
                if candidates:
                    c = candidates[0]
                    response_text = json.dumps([{
                        "entity_id": payload["entity"]["id"],
                        "code": c["code"],
                        "description": c["short_description"],
                        "confidence": 0.92,
                        "match_reason": "Best match from knowledge graph",
                    }])
                else:
                    response_text = json.dumps([{
                        "entity_id": payload["entity"]["id"],
                        "code": "NOT_FOUND",
                        "description": "No match",
                        "confidence": 0.0,
                        "match_reason": "No candidates available",
                    }])
            except (json.JSONDecodeError, KeyError):
                response_text = "[]"
        elif self._call_count < len(self._responses):
            response_text = self._responses[self._call_count]
        else:
            response_text = "[]"

        self._call_count += 1

        # Return a simple object with .content attribute
        return type("AIMessage", (), {"content": response_text})()

    def bind_tools(self, tools):
        return self


@pytest.fixture
def mock_llm():
    """Return a ScriptedLLM instance."""
    return ScriptedLLM()


@pytest.fixture
def auth_headers():
    return {"X-API-Key": "test-api-key-123"}


@pytest.fixture
def client(mock_kg, mock_llm, monkeypatch):
    """FastAPI TestClient with mocked Neo4j and LLM."""
    import graph.graph as gg

    # Clear LRU cache
    gg.get_compiled_graph.cache_clear()

    # Patch build_llm to return our scripted LLM
    monkeypatch.setattr("llm.factory.build_llm", lambda *a, **kw: mock_llm)

    # We need to import app AFTER patching
    from app.main import create_app
    test_app = create_app()
    return TestClient(test_app)
