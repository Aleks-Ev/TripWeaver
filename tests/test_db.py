"""DB tests. Rows below are FAKE fixture data used only in tests (example.test URLs)."""

import csv

import pytest

from tripweaver.db import queries
from tripweaver.db.seed import build_database, connect

HOTEL_COLS = ["city", "name", "district", "stars", "rating", "price_per_night", "currency", "room_type",
              "breakfast_included", "source_url", "price_as_of", "price_is_estimate", "latitude", "longitude"]
ATTR_COLS = ["city", "name", "category", "setting", "avg_duration_h", "tags", "price", "currency",
             "source_url", "price_as_of", "price_is_estimate", "rating"]


def _write(path, cols, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


@pytest.fixture()
def db(tmp_path):
    seed = tmp_path / "seed"
    seed.mkdir()
    u, d = "https://example.test/x", "2026-12-01"
    _write(seed / "hotels.csv", HOTEL_COLS, [
        dict(city="Tokyo", name="Fake Hotel A", stars=3, price_per_night=12000, currency="JPY", source_url=u, price_as_of=d),
        dict(city="Tokyo", name="Fake Hotel B", stars=4, price_per_night=25000, currency="JPY", source_url=u, price_as_of=d),
        dict(city="Kyoto", name="Fake Hotel C", stars=3, price_per_night=15000, currency="JPY", source_url=u, price_as_of=d),
        dict(city="Tokyo", name="No Price Hotel", currency="JPY", source_url=u, price_as_of=d),  # skipped
        dict(city="Atlantis", name="Bad City", price_per_night=1, currency="JPY", source_url=u, price_as_of=d),
    ])
    _write(seed / "attractions.csv", ATTR_COLS, [
        dict(city="Tokyo", name="Fake Museum", category="museum", setting="indoor", tags="history;art",
             price=1000, currency="JPY", source_url=u, price_as_of=d, rating=4.5),
        dict(city="Tokyo", name="Fake Park", category="park", setting="outdoor", tags="nature",
             price=0, currency="JPY", source_url=u, price_as_of=d, rating=4.0),
        dict(city="Kyoto", name="Fake Temple", category="temple", setting="outdoor", tags="history",
             price=500, currency="JPY", source_url=u, price_as_of=d, price_is_estimate=1),
        dict(city="Kyoto", name="No Source", category="museum", setting="indoor", price=100, currency="JPY"),
    ])
    _write(seed / "cost_assumptions.csv",
           ["city", "level", "food_per_person_day", "transport_per_person_day", "currency", "source_url", "as_of"],
           [dict(city="Tokyo", level="mid", food_per_person_day=4000, transport_per_person_day=1200, currency="JPY")])
    path = tmp_path / "t.sqlite"
    report = build_database(path, seed)
    conn = connect(path)
    yield conn, report
    conn.close()


def test_seed_counts_and_skips(db):
    _, report = db
    assert report.inserted == {"cities": 3, "hotels": 3, "attractions": 3, "cost_assumptions": 1}
    assert len(report.skipped) == 3
    assert any("No Price Hotel" in s for s in report.skipped)
    assert any("unknown city 'Atlantis'" in s for s in report.skipped)


def test_hotels_filter_and_order(db):
    conn, _ = db
    hs = queries.hotels_in_city(conn, "tokyo")
    assert [h.name for h in hs] == ["Fake Hotel A", "Fake Hotel B"]
    assert [h.name for h in queries.hotels_in_city(conn, "Tokyo", max_price_per_night=20000)] == ["Fake Hotel A"]
    assert [h.name for h in queries.hotels_in_city(conn, "Tokyo", min_stars=4)] == ["Fake Hotel B"]


def test_attraction_filters(db):
    conn, _ = db
    indoor = queries.attractions_in_city(conn, "Tokyo", settings=["indoor"])
    assert [a.name for a in indoor] == ["Fake Museum"]
    assert indoor[0].tags == ["art", "history"]
    assert [a.name for a in queries.attractions_in_city(conn, "Tokyo", max_price=0)] == ["Fake Park"]
    assert [a.name for a in queries.attractions_in_city(conn, "Tokyo", tags=["nature"])] == ["Fake Park"]
    kyoto = queries.attractions_in_city(conn, "Kyoto", categories=["temple"])
    assert kyoto[0].price_is_estimate is True


def test_aggregations(db):
    conn, _ = db
    stats = {s["city"]: s for s in queries.hotel_price_stats(conn)}
    assert stats["Tokyo"]["n"] == 2 and stats["Tokyo"]["avg_price"] == 18500
    cats = queries.attraction_category_stats(conn, "Tokyo")
    park = next(c for c in cats if c["category"] == "park")
    assert park["n_free"] == 1 and park["indoor_share"] == 0
    assert queries.cost_assumption(conn, "Tokyo")["food_per_person_day"] == 4000
    assert queries.cost_assumption(conn, "Kyoto") is None
