"""Tests for the db layer (client + queries with mocks)."""

from __future__ import annotations

import pytest

from db.client import sanitize_input


class TestSanitizeInput:
    def test_clean_input_passes(self):
        assert sanitize_input("hypertension") == "hypertension"

    def test_strips_control_chars(self):
        assert sanitize_input("hello\x00world") == "helloworld"

    def test_cypher_injection_blocked(self):
        with pytest.raises(ValueError, match="unsafe"):
            sanitize_input("test; DROP (n)")

    def test_delete_injection_blocked(self):
        with pytest.raises(ValueError, match="unsafe"):
            sanitize_input("test DELETE everything")

    def test_merge_injection_blocked(self):
        with pytest.raises(ValueError, match="unsafe"):
            sanitize_input("test MERGE (n:Node)")

    def test_normal_medical_terms_pass(self):
        assert sanitize_input("Type 2 diabetes mellitus") == "Type 2 diabetes mellitus"
        assert sanitize_input("Essential (primary) hypertension") == "Essential (primary) hypertension"


class TestMockedQueries:
    def test_search_by_keywords(self, mock_kg):
        from db import queries
        results = queries.search_by_keywords(["hypertension"])
        assert len(results) > 0
        assert results[0]["code"] == "I10"

    def test_search_no_results(self, mock_kg):
        from db import queries
        results = queries.search_by_keywords(["xyznonexistent"])
        assert results == []

    def test_get_code(self, mock_kg):
        from db import queries
        result = queries.get_code("I10")
        assert result is not None
        assert result["code"] == "I10"

    def test_get_code_not_found(self, mock_kg):
        from db import queries
        result = queries.get_code("ZZZZ")
        assert result is None

    def test_validate_codes(self, mock_kg):
        from db import queries
        valid = queries.validate_codes(["I10", "E119", "FAKE"])
        assert "I10" in valid
        assert "E119" in valid
        assert "FAKE" not in valid

    def test_count_codes(self, mock_kg):
        from db import queries
        assert queries.count_codes() == 5

    def test_list_chapters(self, mock_kg):
        from db import queries
        chapters = queries.list_chapters()
        assert len(chapters) > 0
