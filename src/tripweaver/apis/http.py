"""Small httpx wrapper: timeout + retries from configs/app.yaml."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class ApiError(RuntimeError):
    """Raised when an API cannot be reached or returns an unusable response."""


def get_json(
    url: str,
    params: dict[str, Any],
    timeout_s: float,
    retries: int,
    client: httpx.Client | None = None,
) -> Any:
    own = client is None
    client = client or httpx.Client(timeout=timeout_s, follow_redirects=True)
    last: Exception | None = None
    try:
        for attempt in range(retries + 1):
            try:
                resp = client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                last = exc
                logger.warning("GET %s failed (attempt %d/%d): %s", url, attempt + 1, retries + 1, exc)
    finally:
        if own:
            client.close()
    raise ApiError(f"{url}: {last}")
