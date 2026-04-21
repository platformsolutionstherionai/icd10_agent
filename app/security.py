"""API key authentication and rate limiting."""

from __future__ import annotations

import hmac
import logging

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from app.config import settings

logger = logging.getLogger(__name__)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(
    request: Request,
    api_key: str | None = Security(_api_key_header),
) -> str:
    """Validate the API key from the X-API-Key header.

    In development mode with no keys configured, authentication is skipped.
    Uses constant-time comparison to prevent timing attacks.
    """
    valid_keys = settings.api_key_list

    # Dev mode: skip auth if no keys configured
    if not valid_keys and settings.is_dev:
        return "dev-no-auth"

    if not api_key:
        raise HTTPException(status_code=401, detail="Missing API key")

    for valid_key in valid_keys:
        if hmac.compare_digest(api_key, valid_key):
            return api_key

    raise HTTPException(status_code=403, detail="Invalid API key")
