"""SQLite cache for external API responses (separate file from the domain DB).

Every entry keeps ``fetched_at`` (UTC) so callers can label stale data honestly.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_cache (
    api           TEXT NOT NULL,
    request_key   TEXT NOT NULL,
    response_json TEXT NOT NULL,
    fetched_at    TEXT NOT NULL,
    PRIMARY KEY (api, request_key)
)
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ApiCache:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.execute(_SCHEMA)

    def get(self, api: str, key: str, max_age: timedelta | None = None) -> tuple[Any, datetime] | None:
        """Return (data, fetched_at) or None. With ``max_age``, older entries count as a miss."""
        row = self._conn.execute(
            "SELECT response_json, fetched_at FROM api_cache WHERE api = ? AND request_key = ?",
            (api, key),
        ).fetchone()
        if row is None:
            return None
        fetched_at = datetime.fromisoformat(row[1])
        if max_age is not None and utcnow() - fetched_at > max_age:
            return None
        return json.loads(row[0]), fetched_at

    def put(self, api: str, key: str, data: Any, fetched_at: datetime | None = None) -> datetime:
        fetched_at = fetched_at or utcnow()
        self._conn.execute(
            "INSERT OR REPLACE INTO api_cache VALUES (?, ?, ?, ?)",
            (api, key, json.dumps(data), fetched_at.isoformat()),
        )
        self._conn.commit()
        return fetched_at

    def close(self) -> None:
        self._conn.close()
