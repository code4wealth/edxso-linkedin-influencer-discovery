# EDXSO LinkedIn School Influencer Discovery

**Status:** Local MVP (Next.js, FastAPI, CLI, SQLite and CSV/JSON exports). Enter an outreach phrase, rank commenters by K–12 relevance, and trace each result back to its posts and comment excerpts. This tool does not scrape, sign in to LinkedIn, or send outreach messages.

| Mode | Data source | Input |
| --- | --- | --- |
| `test` | `LABELED_TEST_DATASET` | [Fictional fixture](backend/data/test_dataset/README.md), not real profiles. |
| `supplied` | `SUPPLIED` | Lawfully acquired JSON ([template](backend/data/supplied/template.json)), or `posts.csv` and `comments.csv` via CLI. URLs alone are not sufficient. |
| `api` | `API` | An authorized licensed vendor; disabled when unconfigured. |

These are the stored and exported source labels. The workspace shows `REAL_CURATED_DATASET` for a configured supplied file, `SUPPLIED_URLS` for uploaded or pasted records, and `COMPLIANT_API` for a configured provider API. Older supplied runs without input-method metadata show `SUPPLIED`. The labels identify the ingestion method; they do not verify the records or their authorization.

## Local setup (Windows PowerShell)

Use Python 3.12+ and Node.js 20.9+. From the repository root:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# Edit the root .env with your authorized model connection settings before running.
Set-Location backend
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --no-access-log
```

In a second terminal, from the repository root:

```powershell
Set-Location frontend
$env:NEXT_PUBLIC_API_BASE_URL = 'http://localhost:8000'
npm ci
npm run dev -- --hostname 127.0.0.1
```

Open <http://localhost:3000>. FastAPI docs are at <http://localhost:8000/docs>; `/health` is a liveness check. Keep both services local; there is no production authentication. For a production frontend build, set `NEXT_PUBLIC_API_BASE_URL` **before** `npm run build`.

The workspace opens the latest saved run when available. Choose a phrase and a data mode in the command row or Discovery Copilot: **Labeled Test Dataset**, **Real Curated CSV** (`SUPPLIED_FILE_PATH`, CSV or JSON), **Supplied URLs / JSON** (upload or paste posts and comments; optional URLs narrow the selection), or **Compliant API** (configured provider). Use a chart bar or source card to filter the roster. Open a commenter row to see the score breakdown, or use a post badge to jump to that post’s stored excerpts. The Copilot accepts topic phrases and filter commands such as `score >= 80` and `org: School Network`. For an existing database, run `python -m alembic upgrade head` before restarting the backend.

If the default ports are occupied, choose unused local ports: change Uvicorn's `--port`, add `--port PORT` to the Next.js command, point `NEXT_PUBLIC_API_BASE_URL` at the new API URL, and set `FRONTEND_ORIGIN` for the backend to the exact browser origin.

On macOS/Linux, copy `.env.example` to `.env` only if it does not exist, then run the same backend commands from `backend/` using `python3 -m venv .venv`, `source .venv/bin/activate`, and `python` instead of the Windows executable path. For the frontend, use `export NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` before the same npm commands.

### Environment variables

Backend `Settings` always loads the **repository-root `.env`**; environment variables override it. Relative backend file paths are based on the repo root. Next.js reads its own environment (use the PowerShell variable above or a frontend `.env.local` with only the public API URL). Never put keys in `NEXT_PUBLIC_*` or commit any `.env`.

| Settings | Purpose |
| --- | --- |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Primary OpenAI-compatible chat. The synthetic live check used `https://api.groq.com/openai/v1` with [`openai/gpt-oss-120b`](https://console.groq.com/docs/model/openai/gpt-oss-120b), if available to your project. For Gemini use `https://generativelanguage.googleapis.com/v1beta/openai/` and an available Gemini chat model. |
| `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY`, `LLM_FALLBACK_MODEL` | Optional chat provider; set all three or leave them blank. For example, `https://api.groq.com/openai/v1` and [`llama-3.3-70b-versatile`](https://console.groq.com/docs/models) if available to your Groq account. Use only providers authorized to process the input. |
| `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL` | Embeddings; same Gemini base URL, model `gemini-embedding-001`. |
| `LLM_BATCH_SIZE`, `LLM_MIN_INTERVAL_SECONDS`, `LLM_USE_RESPONSE_FORMAT`, `LLM_MAX_CALLS`, `EXPLAIN_WITH_LLM` | Chat batch size (5), minimum seconds between chat request starts (2.5), JSON response format hint (on), optional per-run HTTP call cap, and optional evidence selection (off). |
| `DATA_MODE`, `TEST_DATASET_PATH`, `SUPPLIED_FILE_PATH` | Default provider registry mode and input paths. |
| `DATA_PROVIDER_NAME`, `DATA_PROVIDER_BASE_URL`, `DATA_PROVIDER_API_KEY`, `DATA_PROVIDER_SEARCH_PATH`, `DATA_PROVIDER_COMMENTS_PATH`, `DATA_PROVIDER_FIELD_MAPPING` | Licensed vendor configuration. Field mapping uses dotted paths under `posts` and `comments`, with optional `_items` for the array. Search receives `phrase`/`limit`; comments receive `post_url` and optional `post_id`. |
| `SQLITE_DB_PATH`, `POSTS_PER_RUN`, `RETENTION_DAYS`, `COMMENT_EXCERPT_MAX_CHARS` | Local DB path, post cap (5), retention policy for purge (30 days), stored excerpt cap (up to 280). |
| `FRONTEND_ORIGIN`, `NEXT_PUBLIC_API_BASE_URL` | Browser origin allowed by FastAPI (default `http://localhost:3000`), and backend URL baked into the frontend (default `http://localhost:8000`). |

## API and CLI

| API | Purpose |
| --- | --- |
| `GET /health`, `GET /api/providers` | Health and provider configuration status. |
| `POST /api/runs`, `POST /api/discover` | Start `{phrase, mode, posts_per_run?, supplied_data?, use_configured_supplied_file?}`; returns `{run_id}`. For supplied mode choose inline data, the configured file, or a later upload. |
| `POST /api/runs/{id}/supplied` | Upload JSON to a supplied run waiting in `awaiting_data`; not needed with inline `supplied_data`. |
| `GET /api/runs`, `GET /api/runs/{id}` | Run list, progress and warnings. |
| `GET /api/runs/{id}/posts`, `GET /api/runs/{id}/commenters?min_score=&persona=&limit=` | Post metadata/completeness and ranked people with post and comment links. |
| `GET /api/runs/{id}/export.csv`, `GET /api/runs/{id}/export.json`, `GET /api/runs/{id}/export?format=csv\|json` | Download a completed snapshot. |
| `DELETE /api/runs/{id}`, `POST /api/purge` | Delete a run, or purge by optional `older_than_days` (defaults to configured retention). Does not delete downloaded files. |

From `backend/` with the virtual environment active (or substitute `.\.venv\Scripts\python.exe`):

```powershell
$env:LLM_MAX_CALLS = '30' # optional per-run cap, including embeddings and retries
python -m cli run --phrase "K12 B2B Sales" --mode test --posts 5 --top 50 --export-dir ./exports
python -m cli run --phrase "K12 B2B Sales" --mode supplied --supplied-file PATH
python -m cli run --phrase "K12 B2B Sales" --mode api
python -m cli run --resume ID --top 50 --export-dir ./exports/resumed
python -m cli export --run-id ID --format both --out ./exports  # csv, json, or both
python -m cli list-runs
python -m cli purge --run-id ID        # or --older-than-days N
python -m cli audit
```

To test organisation and location extraction with the separate 20-commenter synthetic fixture, set `$env:TEST_DATASET_PATH = 'backend/data/test_dataset_extended/dataset.json'` and run `python -m cli run --mode test --posts 2`. The built-in default remains `backend/data/test_dataset/dataset.json`; remove the environment override to return to it. Both fixtures use `LABELED_TEST_DATASET`.

CSV preserves one row per comment link and neutralizes spreadsheet formulas. JSON groups the same links under posts and under commenters. Both use the run completion time for deterministic `generated_at`. The UI shows `comments_retrieved` against `comment_count_reported` (also `expected_comment_count`). `phrase_match` is `exact|variant|none`, deliberately not the PRD's `semantic`: discovery recognizes normalized variants and excludes `none` from results.

`analysis_quality` is `full`, `partial`, or `degraded` for new ranked runs. Affected rows show `analysis_status=unclassified` and `needs_review`; their scores use embeddings and observed repeat engagement only. Do not interpret them as hybrid ranking or verified persona fit. See the [technical note](TECHNICAL_NOTE.md) for the contrastive scoring method and verification limits.

`--resume` uses the stored posts and embeddings and retries only `needs_review` classifications. It reranks the same run ID without calling the model for evidence selection. Use a new export directory to keep earlier downloads intact.

```mermaid
erDiagram
    RUNS ||--o{ POSTS : discovers
    RUNS ||--o{ COMMENTERS : ranks
    RUNS ||--o{ POST_COMMENT_LINKS : scopes
    POSTS ||--o{ POST_COMMENT_LINKS : receives
    COMMENTERS ||--|{ POST_COMMENT_LINKS : writes
    RUNS ||--o{ LLM_CACHE : owns
```

## Limitations and deliverables

**Latest live synthetic check:** Clean run `7a9a39e2-d83b-421c-b203-8008a76efaa6` used the current prompt for all 50 commenters: **50 classified, 0 needing review**, in **108.36 seconds and 18 model calls**. Six HTTP 429s recovered. Populated role/organisation/location counts were **32/0/0**. Advisor 009 ranked **#6**, keyword vendor 013 **#50**, furniture technician 014 **#35**, and the second 014 identity **#10**. Both synthetic acceptance gates passed.

Personas: 40 `other`, 4 `consultant_advisor`, and 1 each `decision_maker_connector`, `edtech_entrepreneur`, `former_principal`, `network_operator`, `school_director_owner`, and `trustee`. Organisation and location are zero because the synthetic headlines contain no named organisations or locations. An offline test extracts both from a mocked headline and verifies that they are stored. See the [technical note](TECHNICAL_NOTE.md) for the role-count comparison and cache behavior.

Coverage depends on the authorized input. Reported counts expose gaps but cannot recover missing comments. Scores estimate relevance, not verified roles or influence. Check `needs_review` results before using them. Regex redaction is not anonymization. Local SQLite and in-process background tasks are not a durable multi-user service; schedule purge externally if you need automatic retention enforcement.

**Real data: awaiting a lawfully obtained file.** Keep inputs under ignored `real-data/` and all exports under an ignored `exports/` directory. Use a licensed vendor or an authorized file, document the purpose and lawful basis, obtain consent when required, and verify permission for third-party model processing and recording. Use the configured retention period (30 days by default) for DB runs and separately remove downloads and backups. Do not expose this local app publicly without authentication, authorization, a persistent job queue, and scheduled retention.

- App: [`frontend/`](frontend/) and [`backend/`](backend/); migrations under [`backend/migrations/`](backend/migrations/).
- [Technical note](TECHNICAL_NOTE.md), [demo script](docs/DEMO.md), and [acceptance and compliance evidence](docs/ASSIGNMENT_TRACEABILITY.md).
- Demo exports: generated locally under `backend/exports/` by the CLI command above; not tracked. Prefer authorized real supplied data for the final walkthrough.
- Checks: `python -m pytest -q`, `ruff check .`, `ruff format --check .`, `python -m cli audit`; from `frontend/`, `npm run lint` and `npm run build`.
