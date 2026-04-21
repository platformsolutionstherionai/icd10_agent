"""Cypher query functions against the ICD-10 Neo4j knowledge graph.

All user-supplied values are passed as Cypher parameters to prevent injection.

Actual KG schema:
  (ICD10Chapter {chapter_id, title})
    -[:HAS_CATEGORY]->
  (ICD10Category {category_code})
    -[:HAS_SUBCATEGORY]->
  (ICD10Subcategory {subcategory_code})
    -[:HAS_CODE]->
  (ICD10Code {code, short_description, long_description, dotted_code, ...})
"""

from __future__ import annotations

import logging
from typing import Any

from db.client import Neo4jClient

logger = logging.getLogger(__name__)


def _client() -> Neo4jClient:
    return Neo4jClient.get_instance()


def search_by_keywords(
    keywords: list[str],
    chapter_letter: str | None = None,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """Full-text search on ICD-10 code descriptions.

    Uses CONTAINS for each keyword (AND logic) on long_description.
    Searches ICD10Code directly for reliability.
    """
    if not keywords:
        return []

    # Build WHERE clauses for keyword matching (parameterized)
    where_parts = []
    params: dict[str, Any] = {"limit": limit}
    for i, kw in enumerate(keywords):
        param_name = f"kw{i}"
        where_parts.append(f"toLower(c.long_description) CONTAINS toLower(${param_name})")
        params[param_name] = kw

    where_clause = " AND ".join(where_parts)

    cypher = f"""
    MATCH (c:ICD10Code)
    WHERE {where_clause}
    RETURN c.code AS code,
           c.short_description AS short_description,
           c.long_description AS long_description,
           substring(c.code, 0, 1) AS chapter,
           substring(c.code, 0, 3) AS category,
           1.0 AS score
    ORDER BY size(c.long_description) ASC
    LIMIT $limit
    """
    return _client().run(cypher, **params)


_MEDICAL_STOP_WORDS = {
    "with", "the", "and", "for", "from", "that", "this", "not",
    "has", "had", "have", "was", "were", "been", "being",
    "unspecified", "other", "without", "due",
}


def search_by_description(
    text: str,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """Progressive multi-strategy search for ICD-10 codes by description.

    Strategy order:
    1. AND all significant words (most specific)
    2. Drop one word at a time and retry AND (for partial matches)
    3. Try pairs of adjacent words with AND
    4. Fall back: individual word OR search (broadest)
    """
    if not text or not text.strip():
        return []

    all_words = [w.strip().lower() for w in text.split() if len(w.strip()) >= 1]
    # Filter out stop words; keep numbers (clinically significant) even if short
    words = [
        w for w in all_words
        if w not in _MEDICAL_STOP_WORDS and (len(w) >= 3 or w.isdigit())
    ]
    if not words:
        words = [w for w in all_words if len(w) >= 3]
    if not words:
        return []

    # Strategy 1: AND all words
    results = search_by_keywords(words, limit=limit)
    if results:
        return results

    # Strategy 2: Drop one word at a time (try subsets of N-1 words)
    if len(words) > 2:
        for i in range(len(words)):
            subset = words[:i] + words[i + 1:]
            results = search_by_keywords(subset, limit=limit)
            if results:
                return results

    # Strategy 3: Try consecutive pairs of words
    if len(words) >= 2:
        seen_codes: set[str] = set()
        pair_results: list[dict[str, Any]] = []
        for i in range(len(words) - 1):
            pair = [words[i], words[i + 1]]
            hits = search_by_keywords(pair, limit=limit)
            for h in hits:
                if h["code"] not in seen_codes:
                    seen_codes.add(h["code"])
                    pair_results.append(h)
        if pair_results:
            return pair_results[:limit]

    # Strategy 4: Fall back to individual word OR search
    seen_codes_final: set[str] = set()
    all_results: list[dict[str, Any]] = []

    for word in words:
        hits = search_by_keywords([word], limit=limit)
        for h in hits:
            if h["code"] not in seen_codes_final:
                seen_codes_final.add(h["code"])
                all_results.append(h)

    return all_results[:limit]


def search_by_category(
    category: str, limit: int = 20
) -> list[dict[str, Any]]:
    """Get all codes within a 3-character ICD-10 category (e.g. 'A08')."""
    cypher = """
    MATCH (cat:ICD10Category {category_code: $category})-[:HAS_SUBCATEGORY*0..1]->()-[:HAS_CODE]->(c:ICD10Code)
    RETURN c.code AS code,
           c.short_description AS short_description,
           c.long_description AS long_description,
           substring(c.code, 0, 1) AS chapter,
           $category AS category,
           1.0 AS score
    LIMIT $limit
    """
    return _client().run(cypher, category=category.upper(), limit=limit)


def get_code(code: str) -> dict[str, Any] | None:
    """Exact lookup of a single ICD-10 code."""
    normalized = code.upper().replace(".", "")
    cypher = """
    MATCH (c:ICD10Code {code: $code})
    RETURN c.code AS code,
           c.short_description AS short_description,
           c.long_description AS long_description,
           substring(c.code, 0, 1) AS chapter,
           substring(c.code, 0, 3) AS category
    """
    results = _client().run(cypher, code=normalized)
    return results[0] if results else None


def validate_codes(codes: list[str]) -> set[str]:
    """Batch-validate that codes exist in Neo4j. Returns set of existing codes."""
    if not codes:
        return set()

    normalized = [c.upper().replace(".", "") for c in codes]
    cypher = """
    UNWIND $codes AS c
    MATCH (n:ICD10Code {code: c})
    RETURN n.code AS code
    """
    results = _client().run(cypher, codes=normalized)
    return {r["code"] for r in results}


def count_codes() -> int:
    """Count total ICD-10 codes in the graph."""
    results = _client().run("MATCH (c:ICD10Code) RETURN count(c) AS cnt")
    return results[0]["cnt"] if results else 0


def list_chapters() -> list[dict[str, Any]]:
    """List all ICD-10 chapters."""
    cypher = """
    MATCH (ch:ICD10Chapter)
    RETURN ch.chapter_id AS chapter_id, ch.title AS title
    ORDER BY ch.chapter_id
    """
    return _client().run(cypher)
