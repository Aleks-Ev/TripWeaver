# Seed data

Hand-collected records loaded into SQLite by `scripts/seed_db.py`.

Rules (data honesty):
- Every priced row needs `price`/`price_per_night`, `currency`, `source_url` and `price_as_of` (YYYY-MM-DD).
- If a price is an estimate (not an official published price), set `price_is_estimate = 1`.
- Rows with an empty price or `source_url` are **skipped** by the loader (logged), never filled with guesses.
- Free attractions: `price = 0` with a `source_url` confirming free entry.
- `tags` are separated by `;`. `setting` is one of `indoor`, `outdoor`, `mixed`.
- Cities come from `configs/app.yaml`, not from a CSV.
