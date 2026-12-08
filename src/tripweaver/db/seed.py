"""Build the SQLite domain database from ``data/seed/*.csv`` and ``configs/app.yaml``.

Data-honesty rule: rows without a price or ``source_url`` are skipped and logged — never filled
with guessed values.
"""

from __future__ import annotations

import csv
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from tripweaver.config import AppConfig, load_app_config

logger = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


@dataclass
class SeedReport:
    inserted: dict[str, int] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        logger.warning("Seed file missing: %s", path)
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]


def _opt_float(v: str) -> float | None:
    return float(v) if v else None


def _check_date(v: str) -> str:
    return date.fromisoformat(v).isoformat()


def _missing(row: dict[str, str], required: list[str]) -> list[str]:
    return [k for k in required if not row.get(k)]


def seed_cities(conn: sqlite3.Connection, cfg: AppConfig) -> dict[str, int]:
    d = cfg.destination
    for c in d.cities:
        conn.execute(
            "INSERT INTO cities (name, country, latitude, longitude, timezone, local_currency) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
            "latitude=excluded.latitude, longitude=excluded.longitude",
            (c.name, d.country, c.latitude, c.longitude, d.timezone, d.local_currency),
        )
    return {r["name"].lower(): r["id"] for r in conn.execute("SELECT id, name FROM cities")}


def _city_id(cities: dict[str, int], name: str, where: str, report: SeedReport) -> int | None:
    cid = cities.get(name.lower())
    if cid is None:
        report.skipped.append(f"{where}: unknown city '{name}'")
    return cid


def seed_hotels(conn, rows, cities, report: SeedReport) -> int:
    n = 0
    for i, r in enumerate(rows, start=2):
        where = f"hotels.csv:{i} ({r.get('name')})"
        miss = _missing(r, ["city", "name", "price_per_night", "currency", "source_url", "price_as_of"])
        if miss:
            report.skipped.append(f"{where}: missing {miss}")
            continue
        cid = _city_id(cities, r["city"], where, report)
        if cid is None:
            continue
        conn.execute(
            "INSERT INTO hotels (city_id, name, district, stars, rating, price_per_night, currency, "
            "room_type, breakfast_included, source_url, price_as_of, price_is_estimate, latitude, longitude) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, r["name"], r.get("district") or None, int(r["stars"]) if r.get("stars") else None,
             _opt_float(r.get("rating", "")), float(r["price_per_night"]), r["currency"].upper(),
             r.get("room_type") or "double", int(r.get("breakfast_included") or 0), r["source_url"],
             _check_date(r["price_as_of"]), int(r.get("price_is_estimate") or 0),
             _opt_float(r.get("latitude", "")), _opt_float(r.get("longitude", ""))),
        )
        n += 1
    return n


def seed_attractions(conn, rows, cities, report: SeedReport) -> int:
    n = 0
    for i, r in enumerate(rows, start=2):
        where = f"attractions.csv:{i} ({r.get('name')})"
        miss = _missing(r, ["city", "name", "category", "setting", "price", "currency",
                            "source_url", "price_as_of"])
        if miss:
            report.skipped.append(f"{where}: missing {miss}")
            continue
        cid = _city_id(cities, r["city"], where, report)
        if cid is None:
            continue
        cur = conn.execute(
            "INSERT INTO attractions (city_id, name, category, setting, price, currency, avg_duration_h, "
            "rating, opening_hours, closed_days, description, latitude, longitude, source_url, "
            "price_as_of, price_is_estimate) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, r["name"], r["category"].lower(), r["setting"].lower(), float(r["price"]),
             r["currency"].upper(), float(r.get("avg_duration_h") or 2.0), _opt_float(r.get("rating", "")),
             r.get("opening_hours") or None, r.get("closed_days") or None, r.get("description") or None,
             _opt_float(r.get("latitude", "")), _opt_float(r.get("longitude", "")), r["source_url"],
             _check_date(r["price_as_of"]), int(r.get("price_is_estimate") or 0)),
        )
        for tag in filter(None, (t.strip().lower() for t in r.get("tags", "").split(";"))):
            conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag,))
            conn.execute(
                "INSERT OR IGNORE INTO attraction_tags (attraction_id, tag_id) "
                "SELECT ?, id FROM tags WHERE name = ?", (cur.lastrowid, tag),
            )
        n += 1
    return n


def seed_cost_assumptions(conn, rows, cities, report: SeedReport) -> int:
    n = 0
    for i, r in enumerate(rows, start=2):
        where = f"cost_assumptions.csv:{i}"
        miss = _missing(r, ["city", "level", "food_per_person_day", "transport_per_person_day", "currency"])
        if miss:
            report.skipped.append(f"{where}: missing {miss}")
            continue
        cid = _city_id(cities, r["city"], where, report)
        if cid is None:
            continue
        conn.execute(
            "INSERT OR REPLACE INTO cost_assumptions VALUES (?,?,?,?,?,?,?)",
            (cid, r["level"], float(r["food_per_person_day"]), float(r["transport_per_person_day"]),
             r["currency"].upper(), r.get("source_url") or None, r.get("as_of") or None),
        )
        n += 1
    return n


def build_database(db_path: Path, seed_dir: Path, cfg: AppConfig | None = None) -> SeedReport:
    """(Re)create the database file from scratch and load all seed data."""
    cfg = cfg or load_app_config()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    report = SeedReport()
    conn = connect(db_path)
    try:
        create_schema(conn)
        cities = seed_cities(conn, cfg)
        report.inserted["cities"] = len(cities)
        report.inserted["hotels"] = seed_hotels(conn, _read_csv(seed_dir / "hotels.csv"), cities, report)
        report.inserted["attractions"] = seed_attractions(
            conn, _read_csv(seed_dir / "attractions.csv"), cities, report)
        report.inserted["cost_assumptions"] = seed_cost_assumptions(
            conn, _read_csv(seed_dir / "cost_assumptions.csv"), cities, report)
        conn.commit()
    finally:
        conn.close()
    for msg in report.skipped:
        logger.warning("Skipped %s", msg)
    return report
