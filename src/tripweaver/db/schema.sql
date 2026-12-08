-- TripWeaver domain database (SQLite). Built from data/seed/*.csv by scripts/seed_db.py.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS cities (
    id             INTEGER PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE,
    country        TEXT NOT NULL,
    latitude       REAL NOT NULL,
    longitude      REAL NOT NULL,
    timezone       TEXT NOT NULL,
    local_currency TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hotels (
    id                 INTEGER PRIMARY KEY,
    city_id            INTEGER NOT NULL REFERENCES cities(id),
    name               TEXT NOT NULL,
    district           TEXT,
    stars              INTEGER CHECK (stars BETWEEN 1 AND 5),
    rating             REAL CHECK (rating BETWEEN 0 AND 10),
    price_per_night    REAL NOT NULL CHECK (price_per_night >= 0),
    currency           TEXT NOT NULL,
    room_type          TEXT DEFAULT 'double',
    breakfast_included INTEGER NOT NULL DEFAULT 0,
    latitude           REAL,
    longitude          REAL,
    source_url         TEXT NOT NULL,
    price_as_of        TEXT NOT NULL,
    price_is_estimate  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS attractions (
    id                INTEGER PRIMARY KEY,
    city_id           INTEGER NOT NULL REFERENCES cities(id),
    name              TEXT NOT NULL,
    category          TEXT NOT NULL,
    setting           TEXT NOT NULL CHECK (setting IN ('indoor', 'outdoor', 'mixed')),
    price             REAL NOT NULL DEFAULT 0 CHECK (price >= 0),
    currency          TEXT NOT NULL,
    is_free           INTEGER GENERATED ALWAYS AS (price = 0) VIRTUAL,
    avg_duration_h    REAL NOT NULL DEFAULT 2.0,
    rating            REAL,
    opening_hours     TEXT,
    closed_days       TEXT,
    description       TEXT,
    latitude          REAL,
    longitude         REAL,
    source_url        TEXT NOT NULL,
    price_as_of       TEXT NOT NULL,
    price_is_estimate INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tags (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS attraction_tags (
    attraction_id INTEGER NOT NULL REFERENCES attractions(id) ON DELETE CASCADE,
    tag_id        INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (attraction_id, tag_id)
);

-- Per-person daily food/transport assumptions; always shown as estimates.
CREATE TABLE IF NOT EXISTS cost_assumptions (
    city_id                  INTEGER NOT NULL REFERENCES cities(id),
    level                    TEXT NOT NULL CHECK (level IN ('budget', 'mid', 'comfort')),
    food_per_person_day      REAL NOT NULL,
    transport_per_person_day REAL NOT NULL,
    currency                 TEXT NOT NULL,
    source_url               TEXT,
    as_of                    TEXT,
    PRIMARY KEY (city_id, level)
);

CREATE INDEX IF NOT EXISTS idx_hotels_city_price ON hotels(city_id, price_per_night);
CREATE INDEX IF NOT EXISTS idx_attr_city_setting ON attractions(city_id, setting, category);
