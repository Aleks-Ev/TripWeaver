"""All SQL used by TripWeaver lives here (single place → easy to port to another RDBMS).

Functions take an open ``sqlite3.Connection`` (see :func:`tripweaver.db.seed.connect`) and return
pydantic rows from :mod:`tripweaver.schemas`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from tripweaver.schemas import Attraction, Hotel

_HOTEL_SELECT = """
SELECT h.id, c.name AS city, h.name, h.district, h.stars, h.rating, h.price_per_night, h.currency,
       h.room_type, h.breakfast_included, h.latitude, h.longitude, h.source_url, h.price_as_of,
       h.price_is_estimate
FROM hotels h JOIN cities c ON c.id = h.city_id
"""

_ATTR_SELECT = """
SELECT a.id, c.name AS city, a.name, a.category, a.setting, a.price, a.currency,
       a.avg_duration_h AS duration_h, a.rating, a.description, a.latitude, a.longitude,
       a.source_url, a.price_as_of, a.price_is_estimate,
       (SELECT group_concat(t.name, ';') FROM attraction_tags at JOIN tags t ON t.id = at.tag_id
        WHERE at.attraction_id = a.id) AS tags
FROM attractions a JOIN cities c ON c.id = a.city_id
"""


def _hotel(row: sqlite3.Row) -> Hotel:
    d = dict(row)
    d["breakfast_included"] = bool(d["breakfast_included"])
    d["price_is_estimate"] = bool(d["price_is_estimate"])
    return Hotel.model_validate(d)


def _attraction(row: sqlite3.Row) -> Attraction:
    d = dict(row)
    d["tags"] = sorted(d["tags"].split(";")) if d["tags"] else []
    d["price_is_estimate"] = bool(d["price_is_estimate"])
    return Attraction.model_validate(d)


def hotels_in_city(
    conn: sqlite3.Connection,
    city: str,
    max_price_per_night: float | None = None,
    min_stars: int | None = None,
    limit: int = 20,
) -> list[Hotel]:
    """Hotels in a city, cheapest first, optionally capped by nightly price (in DB currency)."""
    sql = _HOTEL_SELECT + " WHERE lower(c.name) = lower(?)"
    params: list = [city]
    if max_price_per_night is not None:
        sql += " AND h.price_per_night <= ?"
        params.append(max_price_per_night)
    if min_stars is not None:
        sql += " AND h.stars >= ?"
        params.append(min_stars)
    sql += " ORDER BY h.price_per_night ASC, h.rating DESC LIMIT ?"
    params.append(limit)
    return [_hotel(r) for r in conn.execute(sql, params)]


def attractions_in_city(
    conn: sqlite3.Connection,
    city: str,
    settings: Sequence[str] | None = None,
    categories: Sequence[str] | None = None,
    tags: Sequence[str] | None = None,
    max_price: float | None = None,
    limit: int = 50,
) -> list[Attraction]:
    """Attractions filtered by setting (indoor/outdoor/mixed), category, any-of tags and max price."""
    sql = _ATTR_SELECT + " WHERE lower(c.name) = lower(?)"
    params: list = [city]
    if settings:
        sql += f" AND a.setting IN ({','.join('?' * len(settings))})"
        params += [s.lower() for s in settings]
    if categories:
        sql += f" AND a.category IN ({','.join('?' * len(categories))})"
        params += [c.lower() for c in categories]
    if tags:
        sql += (" AND EXISTS (SELECT 1 FROM attraction_tags at JOIN tags t ON t.id = at.tag_id"
                f" WHERE at.attraction_id = a.id AND t.name IN ({','.join('?' * len(tags))}))")
        params += [t.lower() for t in tags]
    if max_price is not None:
        sql += " AND a.price <= ?"
        params.append(max_price)
    sql += " ORDER BY a.rating DESC NULLS LAST, a.price ASC LIMIT ?"
    params.append(limit)
    return [_attraction(r) for r in conn.execute(sql, params)]


def hotel_price_stats(conn: sqlite3.Connection) -> list[dict]:
    """Per city: hotel count, min/avg/max nightly price (aggregation for UI and report)."""
    sql = """
    SELECT c.name AS city, h.currency, COUNT(*) AS n, MIN(h.price_per_night) AS min_price,
           ROUND(AVG(h.price_per_night), 2) AS avg_price, MAX(h.price_per_night) AS max_price
    FROM hotels h JOIN cities c ON c.id = h.city_id
    GROUP BY c.name, h.currency ORDER BY c.name
    """
    return [dict(r) for r in conn.execute(sql)]


def attraction_category_stats(conn: sqlite3.Connection, city: str | None = None) -> list[dict]:
    """Per city and category: count, free count, average price, indoor share."""
    sql = """
    SELECT c.name AS city, a.category, COUNT(*) AS n, SUM(a.is_free) AS n_free,
           ROUND(AVG(a.price), 2) AS avg_price,
           ROUND(AVG(CASE WHEN a.setting = 'indoor' THEN 1.0 ELSE 0.0 END), 2) AS indoor_share
    FROM attractions a JOIN cities c ON c.id = a.city_id
    """
    params: list = []
    if city:
        sql += " WHERE lower(c.name) = lower(?)"
        params.append(city)
    sql += " GROUP BY c.name, a.category ORDER BY c.name, n DESC"
    return [dict(r) for r in conn.execute(sql, params)]


def cost_assumption(conn: sqlite3.Connection, city: str, level: str = "mid") -> dict | None:
    """Food/transport per-person daily estimate for a city and budget level, or None."""
    row = conn.execute(
        "SELECT ca.* FROM cost_assumptions ca JOIN cities c ON c.id = ca.city_id "
        "WHERE lower(c.name) = lower(?) AND ca.level = ?", (city, level),
    ).fetchone()
    return dict(row) if row else None
