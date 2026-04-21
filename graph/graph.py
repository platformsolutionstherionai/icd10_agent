"""LangGraph StateGraph builder and agent runner for ICD-10 coding."""

from __future__ import annotations

import logging
import time
import uuid
from functools import lru_cache
from typing import Any

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, StateGraph

from core.nodes import (
    make_extraction_node,
    make_reasoning_node,
    retrieval_node,
    validation_node,
)
from core.state import AgentState

logger = logging.getLogger(__name__)


def build_graph(llm: BaseChatModel) -> StateGraph:
    """Build the 4-node ICD-10 coding pipeline.

    Flow: extraction → retrieval → reasoning → validation → END
    """
    graph = StateGraph(AgentState)

    # Register nodes
    graph.add_node("extraction", make_extraction_node(llm))
    graph.add_node("retrieval", retrieval_node)
    graph.add_node("reasoning", make_reasoning_node(llm))
    graph.add_node("validation", validation_node)

    # Linear pipeline
    graph.set_entry_point("extraction")
    graph.add_edge("extraction", "retrieval")
    graph.add_edge("retrieval", "reasoning")
    graph.add_edge("reasoning", "validation")
    graph.add_edge("validation", END)

    return graph


@lru_cache(maxsize=6)
def get_compiled_graph(provider: str, model: str | None = None):
    """Get a compiled graph cached by (provider, model)."""
    from llm.factory import build_llm

    llm = build_llm(provider, model)  # type: ignore[arg-type]
    return build_graph(llm).compile()


def run_graph(
    diagnosis: str,
    provider: str,
    model: str | None = None,
    transaction_id: str | None = None,
) -> dict[str, Any]:
    """Run the ICD-10 coding graph for a single diagnosis string.

    Args:
        diagnosis: Free-text disease description (can contain multiple conditions).
        provider: LLM provider name.
        model: Optional model override.
        transaction_id: Optional transaction ID (generated if not provided).

    Returns:
        Dict with transaction_id, results, elapsed_ms, and metadata.
    """
    txn_id = transaction_id or str(uuid.uuid4())
    logger.info("[%s] Compiling graph for provider=%s model=%s", txn_id, provider, model)
    compiled = get_compiled_graph(provider, model)
    logger.info("[%s] Graph compiled OK", txn_id)

    initial_state: AgentState = {
        "transaction_id": txn_id,
        "raw_input": diagnosis,
        "entities": [],
        "retrieval_hits": [],
        "kg_pool": {},
        "reasoning_results": [],
        "validated_results": [],
        "error": None,
    }

    logger.info(
        "Running ICD-10 graph for transaction %s", txn_id,
        extra={"transaction_id": txn_id, "provider": provider, "model": model},
    )

    start = time.perf_counter()
    final_state = compiled.invoke(initial_state)
    elapsed_ms = round((time.perf_counter() - start) * 1000)

    validated = final_state.get("validated_results", [])
    results = [
        {
            "code": v["code"],
            "description": v["description"],
            "match_reason": v["match_reason"],
            "confidence": v["confidence"],
        }
        for v in validated
        if v["code"] != "NOT_FOUND"
    ]

    # Include NOT_FOUND entries for unmatched entities
    not_found = [
        {
            "code": "NOT_FOUND",
            "description": v["entity_text"],
            "match_reason": v["match_reason"],
            "confidence": 0.0,
        }
        for v in validated
        if v["code"] == "NOT_FOUND"
    ]

    return {
        "transaction_id": txn_id,
        "results": results + not_found,
        "entities_extracted": len(final_state.get("entities", [])),
        "candidates_retrieved": len(final_state.get("kg_pool", {})),
        "elapsed_ms": elapsed_ms,
        "error": final_state.get("error"),
    }


def get_graph_visualization(provider: str, model: str | None = None) -> dict[str, Any]:
    """Return the graph structure for the /debug/graph endpoint."""
    return {
        "nodes": [
            {"id": "extraction", "description": "Parse input into distinct medical entities using LLM"},
            {"id": "retrieval", "description": "Query Neo4j for ICD-10 candidates per entity"},
            {"id": "reasoning", "description": "LLM compares entities against retrieved ICD-10 definitions"},
            {"id": "validation", "description": "Cross-reference results against KG to eliminate hallucinations"},
        ],
        "edges": [
            {"from": "__start__", "to": "extraction"},
            {"from": "extraction", "to": "retrieval"},
            {"from": "retrieval", "to": "reasoning"},
            {"from": "reasoning", "to": "validation"},
            {"from": "validation", "to": "__end__"},
        ],
        "config": {
            "provider": provider,
            "model": model,
        },
    }
