"""Provider-agnostic LLM factory supporting Gemini, OpenAI, and Claude."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Literal

from langchain_core.language_models import BaseChatModel

logger = logging.getLogger(__name__)

LLMProvider = Literal["gemini", "openai", "claude"]

# Default models per provider
_DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o",
    "claude": "claude-sonnet-4-20250514",
}

# Env var names per provider
_API_KEY_ENV: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "claude": "ANTHROPIC_API_KEY",
}


def _get_api_key(provider: str) -> str:
    """Read the API key from environment, raising a clear error if missing."""
    env_var = _API_KEY_ENV.get(provider, "")
    key = os.environ.get(env_var, "")

    # Also load from .env via dotenv if not already set
    if not key:
        from dotenv import load_dotenv
        load_dotenv()
        key = os.environ.get(env_var, "")

    if not key:
        raise ValueError(
            f"API key not set. Please set the {env_var} environment variable "
            f"in your .env file or system environment."
        )
    return key


def build_llm(
    provider: LLMProvider,
    model: str | None = None,
    temperature: float = 0.0,
    max_tokens: int = 4096,
    timeout: int = 60,
) -> BaseChatModel:
    """Build an LLM instance for the given provider.

    Args:
        provider: One of "gemini", "openai", "claude".
        model: Model name override. Uses provider default if None.
        temperature: Sampling temperature.
        max_tokens: Maximum output tokens.
        timeout: Request timeout in seconds.

    Returns:
        A LangChain BaseChatModel instance.

    Raises:
        ValueError: If provider is unsupported or API key is missing.
    """
    model = model or _DEFAULT_MODELS.get(provider, "")
    api_key = _get_api_key(provider)

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=api_key,
            temperature=temperature,
            max_output_tokens=max_tokens,
            timeout=timeout,
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model,
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )

    if provider == "claude":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=model,
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )

    raise ValueError(f"Unsupported LLM provider: {provider!r}. Use 'gemini', 'openai', or 'claude'.")


@lru_cache(maxsize=6)
def get_default_llm(provider: str, model: str | None = None) -> BaseChatModel:
    """Cached LLM instance for the given provider+model pair."""
    return build_llm(provider, model)  # type: ignore[arg-type]
