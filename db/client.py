"""Neo4j client singleton with connection management."""

from __future__ import annotations

import logging
import re
from contextlib import contextmanager
from typing import Any, Generator

from neo4j import GraphDatabase, Session

logger = logging.getLogger(__name__)

# Dangerous Cypher patterns for injection prevention
_CYPHER_INJECTION_PATTERN = re.compile(
    r"(//|;|\bMERGE\b|\bDELETE\b|\bDETACH\b|\bDROP\b|\bCREATE\b|\bSET\b|\bREMOVE\b|\bCALL\b)",
    re.IGNORECASE,
)


class Neo4jClient:
    """Thread-safe Neo4j driver wrapper (singleton pattern)."""

    _instance: Neo4jClient | None = None

    def __init__(self) -> None:
        self._driver = None
        self._uri: str = ""
        self._user: str = ""
        self._password: str = ""
        self._database: str = "neo4j"

    @classmethod
    def get_instance(cls) -> Neo4jClient:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def connect(
        self, uri: str, user: str, password: str, database: str = "neo4j"
    ) -> None:
        self._uri = uri
        self._user = user
        self._password = password
        self._database = database
        self._driver = GraphDatabase.driver(uri, auth=(user, password))
        self._driver.verify_connectivity()
        logger.info("Neo4j connected to %s", uri)

    def close(self) -> None:
        if self._driver:
            self._driver.close()
            self._driver = None
            logger.info("Neo4j connection closed")

    @contextmanager
    def session(self) -> Generator[Session, None, None]:
        if not self._driver:
            raise RuntimeError("Neo4j client not connected. Call connect() first.")
        with self._driver.session(database=self._database) as s:
            yield s

    def run(self, cypher: str, **params: Any) -> list[dict[str, Any]]:
        """Execute a Cypher query and return list of record dicts."""
        with self.session() as session:
            result = session.run(cypher, **params)
            return [dict(record) for record in result]

    @property
    def connected(self) -> bool:
        return self._driver is not None


def sanitize_input(value: str) -> str:
    """Sanitize user input to prevent Cypher injection.

    Raises ValueError if dangerous patterns are detected.
    All user values should be passed as Cypher parameters ($param),
    but this is a defense-in-depth measure.
    """
    if _CYPHER_INJECTION_PATTERN.search(value):
        raise ValueError(f"Potentially unsafe input detected: {value!r}")
    # Strip control characters
    return re.sub(r"[\x00-\x1f\x7f]", "", value).strip()
