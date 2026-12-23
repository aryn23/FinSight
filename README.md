# FinSight — AI-Powered Annual Report Analyzer

FinSight is a full-stack financial document intelligence platform built with **FastAPI**, **PyMuPDF**, **Sentence Transformers**, **ChromaDB**, **Google Gemini (`google-genai`)**, **Pandas/NumPy**, and **React + Vite + Plotly.js**.

---

## 1. Project Overview

FinSight enables analysts, students, and researchers to upload PDF annual reports, extract structured page-wise text, index semantic chunks locally in ChromaDB, ask grounded natural-language questions with exact page citations, extract deterministic financial metrics, compute standard financial ratios, visualize multi-year trends, and compare compatible reports side by side.

## 2. Problem Statement

Annual reports routinely span hundreds of pages mixing dense narrative disclosures, multi-year financial statements, and footnotes. Manually locating verified figures, tracking page citations, and comparing periods is slow and error-prone—while passing raw PDFs directly to general-purpose LLMs risks hallucinated numbers and unverified claims. FinSight separates **deterministic retrieval and arithmetic** from **grounded LLM synthesis** so every answer and ratio retains traceable provenance.

## 3. Features

- **Validated PDF Upload** — `%PDF-` magic-byte verification, `.pdf` extension check, 50 MB streaming limit, filename sanitization, UUID storage, path-traversal protection.
- **Page-Wise PDF Extraction** — PyMuPDF (`import pymupdf`) preserves 1-indexed page numbers, metadata, character counts, and conservative low-text/scanned-PDF warnings.
- **Conservative Financial Preprocessing & Chunking** — cleans whitespace/control chars while preserving `₹`, `$`, `€`, `£`, `%`, commas, decimals, negative accounting values, and dates; paragraph/sentence-aware overlapping chunks with page metadata.
- **Local Embeddings & Persistent Vector DB** — `all-MiniLM-L6-v2` (384-d normalized vectors) run strictly locally; stored in persistent ChromaDB (`finsight_reports`, cosine space) with idempotent upserts and scalar metadata.
- **Semantic Search** — ranked chunk retrieval with optional `report_id` filtering and similarity scores.
- **Grounded RAG Q&A** — stateless `google-genai` pipeline (`gemini-3.6-flash` default) with relevance-threshold short-circuiting, strict grounding instructions, prompt-injection neutralization, and verified `SourceCitation` records.
- **Deterministic Financial Analysis** — extracts 16 canonical metrics (Indian & international number formats), calculates 10 ratios via Python/Pandas/NumPy (never Gemini), flags missing/ambiguous items, builds factual multi-year trends, and validates company/period/scope compatibility before comparing reports.
- **Editorial Financial Research Frontend** — React + Vite + Plotly.js interface with Dashboard, Upload Report, Report Workspace, AI Research (Chat), Financial Analysis, and Company Comparison pages.

## 4. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, `pydantic-settings` |
| **PDF Processing** | PyMuPDF (`pymupdf`) |
| **Embeddings** | Sentence Transformers (`all-MiniLM-L6-v2`, 384 dimensions, local inference) |
| **Vector Database** | ChromaDB (`PersistentClient`, cosine distance) |
| **LLM** | Google Gemini via `google-genai` SDK |
| **Financial Engine** | Pandas, NumPy |
| **Frontend** | React 19, Vite 6, React Router, Axios, Plotly.js (`plotly.js-dist-min`), Lucide icons |
| **Testing** | `pytest`, FastAPI `TestClient` (`httpx`) |
| **Deployment** | Docker, Render Blueprint (`render.yaml`), Vercel (`frontend/vercel.json`) |

## 5. System Architecture

```mermaid
flowchart LR
    UI["React + Vite Frontend<br/>(Plotly.js Charts)"] -->|REST / JSON| API["FastAPI Backend<br/>(CORS + Security Headers)"]
    API --> UP["Upload & Validation<br/>file_service.py"]
    UP --> FS[("Persistent DATA_DIR<br/>annual_reports / metadata")]
    API --> EXT["PyMuPDF Extraction<br/>pdf_extraction_service.py"]
    EXT --> EXJSON[("extracted_text/*.json")]
    EXJSON --> CHK["Preprocessing & Chunking<br/>text_chunking_service.py"]
    CHK --> CHKJSON[("chunks/*.json")]
    CHKJSON --> EMB["Local Embeddings<br/>all-MiniLM-L6-v2"]
    EMB --> VDB[("ChromaDB Persistent Store<br/>finsight_reports")]
    API --> SEARCH["Semantic Search<br/>vector_database_service.py"]
    VDB --> SEARCH
    SEARCH --> RAG["Grounded RAG Service<br/>rag_service.py"]
    RAG --> LLM["Gemini API<br/>google-genai"]
    EXJSON --> FIN["Financial Extraction & Ratios<br/>Pandas / NumPy"]
    FIN --> FINJSON[("financial_analysis/*.json")]
```

## 6. RAG Pipeline

1. Embed the user's question locally using `all-MiniLM-L6-v2`.
2. Retrieve top-`k` chunks from ChromaDB via `semantic_search()` (with optional `report_id` filter).
3. Filter chunks below `RAG_RELEVANCE_THRESHOLD` (default `0.25`). If zero chunks pass, return `status: "insufficient_context"` **without calling Gemini**.
4. Sanitize embedded `<context>`/`</context>` tags in retrieved PDF text and format untrusted reference blocks with source metadata (`report_id`, `filename`, `chunk_id`, `page_numbers`).
5. Prompt Gemini with a strict grounding system instruction enforcing exact units/currency/periods, fact-vs-calculation separation, contradiction reporting, and prompt-injection resistance.
6. Return grounded answer + verified `SourceCitation` entries derived solely from the retrieved metadata.

## 7. PDF Extraction Workflow

- Uses `import pymupdf` (modern PyMuPDF API) and iterates pages 1-indexed.
- Preserves page boundaries, character counts, PDF metadata, and detects empty/low-text pages (`< 20` chars).
- Classifies extraction conservatively: `completed`, `partially_extracted`, `scanned_or_image_based`, or `extraction_failed`.
- Handles corrupted, zero-page, and password-protected PDFs with `422 Unprocessable Content` and never caches failed runs.

## 8. Embedding and Vector Search

- Model weights (`all-MiniLM-L6-v2`, ~91 MB) are loaded lazily and cached via `@lru_cache` so requests never reload the model.
- Vectors are L2-normalized (`384` floats) and indexed into ChromaDB collection `finsight_reports` with `hnsw:space: cosine`.
- Metadata uses scalar values only (`page_numbers` stored as comma-separated string, parsed back to `list[int]` on read).
- Re-indexing is idempotent: `upsert()` updates matching `chunk_id`s in place and removes stale IDs for the same `report_id`.

## 9. Gemini Integration

- Implemented independently in `app/services/llm_service.py` using `google-genai`.
- Model configured via `GEMINI_MODEL` (default: `gemini-3.6-flash`, avoiding deprecated `2.0`/`2.5` Flash models).
- API key (`GEMINI_API_KEY`) is read exclusively server-side from `.env` / environment variables and **never** logged, returned, or exposed to the frontend.
- Maps upstream errors cleanly: `401` (auth), `429` (rate limit), `502` (upstream/empty response), `503` (missing key/network), `504` (timeout).

## 10. Financial Extraction Methodology

- Deterministic regex extraction targeting 16 canonical metrics: `revenue`, `operating_expenses`, `operating_profit`, `ebitda`, `profit_before_tax`, `net_income`, `total_assets`, `total_liabilities`, `total_equity`, `current_assets`, `current_liabilities`, `cash_and_equivalents`, `total_borrowings`, `operating_cash_flow`, `investing_cash_flow`, `financing_cash_flow`.
- Parses Indian (`1,23,456.78`) and international (`1,234,567.89`) number formats and accounting parentheses negatives (`(450.25)`).
- Separates `consolidated` vs. `standalone` and `annual` vs. `quarterly` statements.
- Never assumes missing values are zero; ambiguous/unaligned multi-value lines and narrative estimates are skipped and recorded in `ambiguous_findings`.
- Every extracted metric carries provenance (`value`, `raw_value`, `currency`, `unit`, `financial_year`, `page_number`, `extraction_confidence`, `source_evidence`).

## 11. Financial Ratio Formulas

Calculated deterministically using **Python, Pandas, and NumPy** (unrounded internally in `raw_value`; rounded for display in `value`):

| Ratio | Formula | Average Balance? |
| :--- | :--- | :--- |
| Revenue Growth (%) | `((Revenue_t - Revenue_{t-1}) / \|Revenue_{t-1}\|) * 100` | No |
| Net Profit Growth (%) | `((NetIncome_t - NetIncome_{t-1}) / \|NetIncome_{t-1}\|) * 100` | No |
| Operating Profit Margin (%) | `(OperatingProfit / Revenue) * 100` | No |
| Net Profit Margin (%) | `(NetIncome / Revenue) * 100` | No |
| Current Ratio | `CurrentAssets / CurrentLiabilities` | No |
| Debt-to-Equity Ratio | `TotalBorrowings / TotalEquity` | No |
| Return on Equity / ROE (%) | `(NetIncome / AverageTotalEquity) * 100` | Yes* |
| Return on Assets / ROA (%) | `(NetIncome / AverageTotalAssets) * 100` | Yes* |
| Asset Turnover (times) | `Revenue / AverageTotalAssets` | Yes* |
| OCF to Net Income | `OperatingCashFlow / NetIncome` | No |

*\*When prior-year balance is unavailable, ending balance is used and explicitly flagged in `average_balance_note`. Division by zero, missing inputs, and incompatible currency/units return `status: "unavailable"`.*

## 12. API Documentation

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check (`{"status": "healthy", "app": "FinSight"}`) |
| `GET` | `/api/v1/reports` | List all uploaded reports with real on-disk processing status |
| `GET` | `/api/v1/reports/{report_id}` | Single report metadata and pipeline status |
| `GET` | `/api/v1/reports/{report_id}/extracted-text` | Retrieve saved page-wise extraction JSON |
| `POST` | `/api/v1/reports/upload` | Upload & validate PDF (`multipart/form-data`, field `file`) |
| `POST` | `/api/v1/reports/{report_id}/extract` | Extract page-wise text via PyMuPDF (`?reextract=true`) |
| `POST` | `/api/v1/reports/{report_id}/chunk` | Preprocess & chunk text (`?rechunk=true`, size/overlap overrides) |
| `POST` | `/api/v1/reports/{report_id}/index` | Generate local embeddings & upsert to ChromaDB |
| `POST` | `/api/v1/search` | Semantic vector similarity search |
| `POST` | `/api/v1/chat/ask` | Stateless grounded RAG Q&A via Gemini |
| `POST` | `/api/v1/reports/{report_id}/financial-analysis` | Extract metrics, compute ratios & trends (`?company_name=`, `?reanalyze=true`) |
| `GET` | `/api/v1/reports/{report_id}/financial-analysis` | Retrieve saved financial analysis JSON |
| `GET` | `/api/v1/reports/compare` | Compare compatible reports (`?report_ids=a&report_ids=b`) |

## 13. Frontend Setup

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Build for production:

```bash
npm --prefix frontend run build
```

## 14. Backend Setup

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add GEMINI_API_KEY for live RAG answers
uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

## 15. Environment Variables

**Backend (`.env`)**

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Environment label |
| `DATA_DIR` | `data` | Root directory for all persistent storage (PDFs, JSON, ChromaDB) |
| `MAX_UPLOAD_SIZE_MB` | `50` | Maximum PDF upload size |
| `CORS_ORIGINS` | `localhost:5173,4173` | Allowed frontend origins (comma-separated or JSON array) |
| `EMBEDDING_MODEL_NAME` | `all-MiniLM-L6-v2` | Local Sentence Transformers model |
| `EMBEDDING_BATCH_SIZE` | `32` | Embedding batch size |
| `CHROMADB_COLLECTION_NAME` | `finsight_reports` | ChromaDB collection name |
| `GEMINI_API_KEY` | *(empty)* | Server-side Gemini API key (never expose to frontend) |
| `GEMINI_MODEL` | `gemini-3.6-flash` | Gemini model ID |
| `GEMINI_TEMPERATURE` | `0.1` | Generation temperature |
| `GEMINI_TIMEOUT_SECONDS` | `30.0` | Upstream Gemini HTTP timeout |
| `RAG_RELEVANCE_THRESHOLD` | `0.25` | Minimum cosine similarity required before prompting Gemini |

**Frontend (`frontend/.env`)**

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Public FastAPI backend base URL (no secrets!) |

## 16. Testing Instructions

```bash
# Backend dependency integrity
.venv/bin/pip check

# Full backend test suite (offline local embeddings; Gemini mocked unless key set)
HF_HUB_OFFLINE=1 .venv/bin/python -m pytest -v

# Frontend production build
npm --prefix frontend run build
```

## 17. Deployment Instructions

> **Important storage requirement:** FinSight stores uploaded PDFs, extracted/chunked/analysis JSON files, and ChromaDB (`chroma.sqlite3` + HNSW index) under `DATA_DIR`. **Do not deploy to ephemeral serverless filesystems without mounting a persistent volume**, or all uploaded reports and vectors will be lost on restart/redeploy.

### Backend (Docker / Render)
1. Use the included [Dockerfile](file:///Volumes/D/Projects/FinSight/Dockerfile) (pre-caches `all-MiniLM-L6-v2` during build so cold starts work offline) and [render.yaml](file:///Volumes/D/Projects/FinSight/render.yaml) (mounts a 5 GB persistent disk at `/var/data/finsight`).
2. Set `GEMINI_API_KEY` and `CORS_ORIGINS` (your deployed frontend URL, e.g., `https://finsight.vercel.app`) in the platform's secret environment settings.
3. Point the health check to `/health`.

### Frontend (Vercel / Static Host)
1. Import the repo with root directory set to `frontend/`.
2. Set `VITE_API_BASE_URL` to your deployed FastAPI URL (never put `GEMINI_API_KEY` here).
3. Included [frontend/vercel.json](file:///Volumes/D/Projects/FinSight/frontend/vercel.json) rewrites SPA routes (`/upload`, `/reports/:id`, `/chat`, `/analysis`, `/compare`) to `/index.html`.

### Alternative Persistent Storage Strategy
If your host cannot mount a persistent disk, replace local disk calls in `file_service.py` with S3/GCS object storage and swap `chromadb.PersistentClient` for a managed ChromaDB server (`HttpClient`) or pgvector.

## 18. Known Limitations

- **No authentication or multi-user isolation:** All uploaded reports share a single workspace. Do not expose publicly with confidential filings without adding auth (e.g., JWT/OAuth) and per-tenant isolation.
- **No OCR:** Scanned or image-only PDF pages are flagged as `scanned_or_image_based`, not OCR'd.
- **Deterministic financial extraction limits:** Regex matching covers standard line-item labels and header-aligned multi-year columns; stylized, rotated, or multi-line PDF tables may be skipped or flagged in `ambiguous_findings`.
- **Stateless chat:** No multi-turn conversation memory yet.
- **Large frontend bundle:** `plotly.js-dist-min` increases the initial JS bundle size (~5.26 MB raw / ~1.60 MB gzip); code-splitting Plotly is recommended before heavy public traffic.
- **Single-process file/ChromaDB storage:** Suitable for single-instance deployments; horizontal multi-replica scaling requires a shared database/object store and external vector DB server.

## 19. Suggested Future Improvements

- Add user authentication, RBAC, and per-tenant report isolation.
- Add OCR fallback (e.g., Tesseract or PaddleOCR) for scanned annual reports.
- Add table-structure extraction (`pdfplumber` / layout models) for complex multi-column statements.
- Add multi-turn conversation history backed by SQLite/PostgreSQL.
- Lazy-load Plotly charts in the frontend to reduce initial bundle size.
- Add Playwright browser E2E tests and GitHub Actions CI.
