"""Application settings loaded from environment / .env file."""

from __future__ import annotations

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Central configuration with env-var overrides."""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    # ── App ──
    app_env: str = "development"
    log_level: str = "INFO"
    debug: bool = False

    # ── API ──
    host: str = "0.0.0.0"
    port: int = 8000
    api_prefix: str = "/api/v1"

    # ── Security ──
    api_keys: str = ""  # comma-separated
    rate_limit_per_minute: int = 60

    # ── LLM ──
    llm_provider: str = "gemini"
    llm_model: str | None = None
    llm_temperature: float = 0.0
    llm_max_tokens: int = 4096
    llm_timeout: int = 60

    # ── Neo4j ──
    neo4j_uri: str = "neo4j://127.0.0.1:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("Welcome1")
    neo4j_database: str = "neo4j"

    # ── LangSmith ──
    langchain_tracing_v2: bool = True
    langchain_project: str = "icd10-agent"
    langchain_api_key: SecretStr | None = None

    @property
    def api_key_list(self) -> list[str]:
        if not self.api_keys:
            return []
        return [k.strip() for k in self.api_keys.split(",") if k.strip()]

    @property
    def is_dev(self) -> bool:
        return self.app_env == "development"


settings = Settings()
