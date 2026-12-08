# TripWeaver — Generative AI Travel Assistant (Japan: Tokyo & Kyoto)

> University **Generative AI Final Project**. TripWeaver turns a trip request (cities, dates, budget,
> currency, preferences) into a **grounded, structured day-by-day itinerary** by combining
> RAG over travel/entry guides, a structured price database, live weather & exchange-rate APIs,
> and a **QLoRA fine-tuned open-weight LLM**.

**Status:** 🚧 Phase 0 — architecture & plan. Results tables below are filled **only** from real runs
(`results/`). Anything not yet executed is marked `NOT RUN YET`.

Legend for steps that need external resources:
🌐 internet/API · 🖥️ GPU · 📄 user-supplied documents · 🔑 API key/token

---

## 1. What it does

| Input | Output |
|-------|--------|
| "3 days in Tokyo + 2 days in Kyoto, 15–19 March, 2 adults, budget 1500 EUR, museums & food, show prices in USD" | Day-by-day itinerary (JSON + Markdown): per day → weather summary, hotel, 2–4 activities with prices (original + converted currency), daily cost, entry/visa notes, tips, and source citations `[S1]`, `[DB:attraction:12]`, `[API:open-meteo]` |

Users can also ask free-form questions ("Do I need a visa as a ... citizen?", "Can I bring medicine?")
answered by RAG with citations.

## 2. Architecture

```
                         ┌──────────────────────── Streamlit UI ────────────────────────┐
                         │ request form · chat · itinerary view · sources · debug panel │
                         └───────────────────────────────┬──────────────────────────────┘
                                                         │ TripRequest (pydantic)
                    ┌────────────────────────────────────┼─────────────────────────────────────┐
                    ▼                                    ▼                                     ▼
          ┌──────────────────┐               ┌────────────────────┐                ┌──────────────────────┐
          │ External APIs 🌐 │               │ SQLite DB          │                │ RAG pipeline         │
          │ Open-Meteo       │               │ cities / hotels /  │                │ query rewrite        │
          │ Frankfurter      │               │ attractions / tags │                │ → BM25 + FAISS (RRF) │
          │ + cache/fallback │               │ filter + aggregate │                │ → cross-encoder      │
          └────────┬─────────┘               └─────────┬──────────┘                │   rerank             │
                   │                                   │                           │ → parent-doc expand  │
                   └──────────────┬────────────────────┘                           └──────────┬───────────┘
                                  ▼                                                           │
                    ┌──────────────────────────────┐                                          │
                    │ Planner (deterministic)      │  hotel + activities/day, rain→indoor,    │
                    │ costs & FX computed in code  │  budget check                            │
                    └──────────────┬───────────────┘                                          │
                                   └───────────────────────┬──────────────────────────────────┘
                                                           ▼
                                  ┌──────────────────────────────────────────┐
                                  │ Generator: Qwen2.5-1.5B (base | QLoRA FT)│
                                  │ prompt config A (baseline) / B (strict)  │
                                  └──────────────────┬───────────────────────┘
                                                     ▼
                           JSON → pydantic validation + numeric-fidelity check → Markdown
```

Key design principle: **numbers come from code, words come from the LLM.** Prices, conversions and
totals are computed deterministically and then verified in the LLM output.

## 3. Tech stack

| Layer | Choice | Why |
|-------|--------|-----|
| Language | Python 3.13 (fallback 3.12) | Wheel support for torch / faiss / bitsandbytes; 3.14 is too new |
| Documents | PyMuPDF, python-docx | Fast, page-level metadata |
| Structured DB | SQLite (+ SQLAlchemy Core or `sqlite3`) | Zero setup, single file, real SQL filtering/aggregation |
| Embeddings | `BAAI/bge-base-en-v1.5` (alt: `intfloat/multilingual-e5-base`) | Strong MTEB retrieval at 110M params, runs on CPU/4 GB GPU |
| Vector index | FAISS (`faiss-cpu`) | Simple, fast, persisted to disk |
| Lexical search | `rank-bm25` | For hybrid retrieval (names, visa codes, exact terms) |
| Reranker | `BAAI/bge-reranker-base` (cross-encoder) | Big precision gain, CPU-feasible for top-20 |
| LLM | `Qwen/Qwen2.5-1.5B-Instruct` | Good JSON/instruction following at small size; fits T4 for QLoRA and 4 GB for 4-bit inference |
| Fine-tuning | `transformers` + `peft` + `trl` (SFT, QLoRA NF4) | Standard, reproducible, free on Colab T4 |
| APIs | Open-Meteo, Frankfurter via `httpx` | Free, no key required |
| UI | Streamlit | Fast to build, good for live demo |
| Eval | pandas, matplotlib, custom metrics | Saved as JSON/CSV/Markdown |

## 4. Repository structure

```
TripWeaver/
├── README.md                  ← you are here
├── pyproject.toml             ← package + dependencies (pip install -e .)
├── requirements.txt           ← pinned deps for local app
├── requirements-finetune.txt  ← deps for Colab training
├── .env.example               ← optional keys (teacher LLM, HF token)
├── configs/
│   ├── app.yaml               ← destination, cities, currencies, default model, paths
│   ├── rag.yaml               ← chunking strategy/size/overlap, top_k, hybrid weights, reranker
│   ├── prompts.yaml           ← which prompt config is active
│   └── finetune.yaml          ← base model, LoRA hyperparameters, dataset paths
├── data/
│   ├── raw_docs/              ← 📄 PUT YOUR PDF/DOCX FILES HERE (≥ 30–40 pages total)
│   ├── processed/             ← extracted pages, chunks (JSONL) per strategy
│   ├── seed/                  ← cities.csv, hotels.csv, attractions.csv (with source_url, price_as_of)
│   ├── db/tripweaver.sqlite   ← structured DB (generated)
│   ├── index/<strategy>/      ← FAISS + BM25 + metadata (generated)
│   └── cache/api_cache.sqlite ← API response cache (generated)
├── src/tripweaver/
│   ├── config.py              ← loads YAML configs
│   ├── schemas.py             ← pydantic: TripRequest, Chunk, Itinerary, DayPlan, ...
│   ├── ingestion/             ← loaders.py, cleaning.py, verify.py
│   ├── db/                    ← schema.sql, seed.py, queries.py
│   ├── apis/                  ← weather.py (Open-Meteo), fx.py (Frankfurter), cache.py
│   ├── rag/                   ← chunking.py, embeddings.py, index.py, bm25.py, hybrid.py,
│   │                            rerank.py, parent_doc.py, query_rewrite.py, retriever.py
│   ├── planning/              ← planner.py (selection + costs), budget.py
│   ├── generation/            ← llm.py (backends), prompts/ (A_baseline, B_structured),
│   │                            generate.py, validate.py, render_md.py
│   └── pipeline.py            ← end-to-end orchestration used by UI + eval
├── app/streamlit_app.py       ← UI
├── scripts/                   ← verify_documents.py, ingest.py, build_index.py, seed_db.py,
│                                smoke_apis.py, plan_trip.py (CLI)
├── finetune/
│   ├── build_dataset.py       ← builds SFT dataset (train/val/held-out)
│   ├── train_qlora.ipynb      ← 🖥️ Colab notebook (also train_qlora.py)
│   ├── compare_base_vs_ft.py  ← same held-out set, both models
│   ├── data/                  ← train.jsonl, val.jsonl, heldout.jsonl
│   └── outputs/               ← adapter/, training_log.json, loss_curve.png (generated)
├── eval/
│   ├── test_cases.yaml        ← ≥ 20 cases with gold sources/constraints
│   ├── metrics.py             ← P@K, R@K, MRR, nDCG, format/citation/numeric checks
│   ├── run_retrieval_eval.py  ← chunking × (baseline | hybrid | +rerank | +parent)
│   ├── run_generation_eval.py ← prompt A vs B, base vs FT, end-to-end
│   └── make_report_tables.py  ← results → Markdown tables + plots
├── results/                   ← all experiment outputs (generated, never hand-edited)
├── tests/                     ← pytest (APIs mocked)
└── docs/
    ├── report_draft.md        ← 5–8 page technical report skeleton
    ├── demo_script.md         ← 20-minute live demo walkthrough
    └── data_sources.md        ← provenance of every document and seed record
```

## 5. Setup

> Windows commands shown (PowerShell). Linux/macOS: use `source .venv/bin/activate`.

```powershell
# 1. Python 3.13 virtual env (3.14 is too new for some ML wheels; fallback: 3.12).
#    The venv lives OUTSIDE the project folder (ASCII path, not synced by OneDrive).
py -3.13 -m venv C:\venvs\tripweaver
C:\venvs\tripweaver\Scripts\Activate.ps1
python -m pip install -U pip
#    torch first, CUDA 12.6 build (GTX 1650; driver ≥ 560). CPU-only machines: drop --index-url.
pip install torch --index-url https://download.pytorch.org/whl/cu126
pip install -e ".[gpu,dev]"         # installs src/tripweaver + dependencies (+ bitsandbytes, pytest)
pytest                              # sanity check

# 2. 📄 Put your travel/entry guides (PDF/DOCX, ≥ 30–40 pages total) into data/raw_docs/
python scripts/verify_documents.py  # prints pages + characters per file and PASS/FAIL

# 3. Build the structured DB from seed CSVs
python scripts/seed_db.py

# 4. 🌐 Check that the APIs respond (and fill the cache)
python scripts/smoke_apis.py

# 5. 🌐 (first run downloads models) Ingest + chunk + index (both chunking strategies)
python scripts/ingest.py
python scripts/build_index.py --strategy all

# 6. 🌐 Run the app (first run downloads Qwen2.5-1.5B ≈ 3 GB)
streamlit run app/streamlit_app.py
```

### Fine-tuning (🖥️ GPU — Google Colab T4 or Kaggle)

1. `python finetune/build_dataset.py` (locally) → `finetune/data/*.jsonl`.
2. Upload `finetune/` to Colab, open `train_qlora.ipynb`, Runtime → T4 GPU, run all.
3. Download `finetune/outputs/adapter/` back into the same path locally.
4. In the UI choose **Model: fine-tuned**, or `configs/app.yaml → generator.mode: finetuned`.

### Hardware notes

| Task | Where | Notes |
|------|-------|-------|
| Ingestion, DB, APIs, BM25 | CPU | seconds |
| Embeddings + reranker | CPU or GTX 1650 4 GB | minutes for ~40 pages |
| LLM inference (1.5B) | 4 GB GPU in 4-bit, or CPU (slow) | fallback: Qwen2.5-0.5B |
| QLoRA training | Colab T4 16 GB | ~20–60 min depending on dataset size |

## 6. Evaluation (≥ 20 test cases)

| Experiment | Compared | Metrics | Result |
|------------|----------|---------|--------|
| E1 Chunking | recursive-fixed vs section-aware | P@5, R@5, MRR, nDCG@5 | NOT RUN YET |
| E2 Reranking | before vs after cross-encoder | P@5, MRR, rank changes | NOT RUN YET |
| E3 Advanced RAG | dense baseline vs hybrid vs hybrid+parent | P@5, R@5, MRR, answer groundedness | NOT RUN YET |
| E4 Prompts | A baseline vs B structured-grounded | JSON validity, schema adherence, citation rate, numeric fidelity | NOT RUN YET |
| E5 Fine-tuning | Qwen2.5-1.5B base vs QLoRA FT (same held-out) | same as E4 + constraint satisfaction | NOT RUN YET |
| E6 End-to-end | full app | all above + latency, usefulness rubric | NOT RUN YET |

Run: `python eval/run_retrieval_eval.py`, `python eval/run_generation_eval.py`,
`python eval/make_report_tables.py`. Outputs → `results/`.

## 7. Honesty & limitations

- Weather is a **forecast** only up to 16 days ahead; beyond that the app shows a clearly labeled
  historical reference (same dates last year) or "unavailable".
- Exchange rates are ECB reference rates via Frankfurter (daily, not real-time).
- Seed prices are collected manually from public sources with `price_as_of` dates; estimates are flagged.
- The fine-tuned model is small (1.5B) due to free-GPU constraints; this is documented, not hidden.

## 8. Docs

- `docs/report_draft.md` — technical report draft · `docs/demo_script.md` — live demo script.
