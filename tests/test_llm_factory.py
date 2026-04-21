"""Tests for the LLM factory."""

from __future__ import annotations

import pytest

from llm.factory import build_llm, _DEFAULT_MODELS


class TestLLMFactory:
    def test_unsupported_provider(self, monkeypatch):
        # Set a fake key so we get past the key check to the provider check
        monkeypatch.setenv("_API_KEY", "fake-key")
        with pytest.raises(ValueError):
            build_llm("unsupported_provider")

    def test_default_models_exist(self):
        assert "gemini" in _DEFAULT_MODELS
        assert "openai" in _DEFAULT_MODELS
        assert "claude" in _DEFAULT_MODELS
