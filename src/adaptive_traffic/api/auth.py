"""Production API-key authentication dependency (fail closed).

Non-production environments stay open for local development and tests. In
production every protected route requires a non-empty configured key and a
constant-time match.
"""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException

from adaptive_traffic.config.settings import get_settings


def api_key_valid(provided: str | None, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(provided or "", expected)


def require_api_key(x_api_key: str | None = Header(None, alias="X-API-Key")) -> None:
    settings = get_settings()
    if settings.environment != "production":
        return
    if not api_key_valid(x_api_key, settings.api_key):
        raise HTTPException(status_code=401, detail="X-API-Key required")
