"""Build data/db/tripweaver.sqlite from data/seed/*.csv. Usage: python scripts/seed_db.py"""

import logging

from tripweaver.config import load_app_config
from tripweaver.db.seed import build_database


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    cfg = load_app_config()
    db_path = cfg.path("db")
    report = build_database(db_path, cfg.path("seed"), cfg)
    print(f"Database: {db_path}")
    for table, n in report.inserted.items():
        print(f"  {table:<17} {n:>4} rows")
    print(f"  skipped rows      {len(report.skipped):>4} (missing price/source - fill data/seed/*.csv)")


if __name__ == "__main__":
    main()
