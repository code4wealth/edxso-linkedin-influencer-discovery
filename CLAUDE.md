# CLAUDE.md — EDXSO LinkedIn School Influencer Discovery Tool

Claude Code reads this file automatically. Treat it as the source of truth. Full requirements live in `PRD.md`.

## Mission
Given a phrase (default `"K12 B2B Sales"`), find 5 recent LinkedIn posts, extract all commenters, analyse them with embeddings + structured LLM classification, rank them by relevance to EDXSO's K-12 outreach, and export results with post-to-commenter traceability.

## HARD RULES (never violate)
1. **ZERO scraping.** No scraping of linkedin.com. No Playwright/Selenium/Puppeteer/requests-against-LinkedIn, no login automation, no cookie/session reuse, no CAPTCHA bypass, no proxy rotation or rate-limit evasion. If a feature seems to need it, stop and ask.
2. **All data enters through the `DataProvider` interface** (`api` | `supplied` | `test`). Nothing else may fetch post or comment data.
3. **Post-to-commenter traceability is mandatory.** Every commenter row must link to >=1 post via `post_comment_links`. Exports must include the mapping. A commenter appearing on several posts is ONE row with MANY links.
4. **PII minimization.** Store only: display name, profile URL/provider ID, headline, public role/org/location, comment excerpt (<=280 chars). No emails, phones, or private data. Honor `RETENTION_DAYS`; support `purge` command.
5. **Structured LLM output only.** Every LLM call returns JSON validated by a Pydantic model; retry once on invalid JSON, then mark the record `needs_review`. Never parse free text.
6. **Hybrid ranking.** Semantic embeddings + LLM classification feed a deterministic weighted formula. Never rank on exact keyword match alone. LLM does classification, code does the arithmetic.
7. **Grounded explanations.** Each ranked person gets a 1–2 sentence explanation citing evidence actually present in their data (headline, comment text). No invented facts.
8. **No fabricated real people.** The test dataset must be obviously synthetic and labeled `DATA_SOURCE: LABELED_TEST_DATASET` everywhere (DB, UI banner, CSV/JSON).
9. **Secrets only in `.env`.** Never commit keys. Keep `.env.example` current.
10. **Prefer real, lawfully obtained data for the final demo** (supplied/api mode); the test dataset is for development and clearly labeled fallback. The assignment forbids fabricated profiles.
11. **Be honest in the UI and docs** about the data source in use.

## Stack
Python 3.12+, FastAPI, SQLite + SQLAlchemy 2.x + Pydantic v2, Typer CLI, Next.js (React, TypeScript) frontend, Gemini/Groq/OpenAI-compatible LLM + embedding endpoints (via `LLM_BASE_URL` / `EMBEDDING_BASE_URL`).

## Planned folder structure
```
.
├── CLAUDE.md  PRD.md  README.md  TECHNICAL_NOTE.md  .env.example
├── .claude/agents/  .claude/skills/
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py            # FastAPI app
│   │   ├── config.py          # settings from .env
│   │   ├── db/                # models.py, session.py
│   │   ├── schemas/           # Pydantic models
│   │   ├── providers/         # base.py, api_provider.py, supplied_provider.py, test_provider.py
│   │   ├── pipeline/          # discovery.py, extraction.py, dedupe.py, analysis.py, ranking.py, export.py
│   │   ├── llm/               # client.py, prompts.py, embeddings.py
│   │   └── routes/
│   ├── cli/                   # Typer entrypoint
│   ├── data/test_dataset/     # synthetic labeled dataset
│   └── tests/
└── frontend/                  # Next.js app
```

## Commands (target; create as you build)
```
# backend
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
pytest -q
ruff check . && ruff format --check .
python -m cli run --phrase "K12 B2B Sales" --mode test
python -m cli audit          # compliance scan

# frontend
cd frontend && npm install && npm run dev      # http://localhost:3000
npm run lint && npm run build
```

## Conventions
- Type hints everywhere; `ruff` + `pytest`. Small pure functions; pipeline stages are independently testable.
- Each stage reads/writes the DB keyed by `run_id`; stages are idempotent and re-runnable.
- Config via one `Settings` class. No `os.getenv` scattered around.
- LLM/embedding calls go through `llm/client.py` only (timeouts, retry, caching by content hash).
- Dedupe key for commenters: normalized profile URL, else provider profile ID, else normalized `name + headline` (flag as `weak_identity`).
- Scores stored with their components so the UI can show "why".
- Commit small, one stage per commit. Conventional commit messages.

## Subagents (in `.claude/agents/`)
- `ingestion-architect` → steps 1–3, 7 (providers, dedupe, traceability)
- `ai-ranking-engineer` → steps 4–5
- `compliance-qa-auditor` → run after every step and before delivery

## Skills (in `.claude/skills/`)
`linkedin-data-adapters`, `k12-persona-ranking`, `export-and-demo-check`. Consult before touching the related area.

## Linear build order (do not skip ahead)
0. Scaffold repo + config + DB models + migrations
1. `DataProvider` interface + test provider + synthetic dataset
2. Pipeline stages 1–3 (phrase → posts → commenters, dedupe, links) + tests
3. Supplied-file provider + API provider skeleton (disabled without keys)
4. Stage 4 AI analysis (embeddings + structured classification) + tests with mocked LLM
5. Stage 5 ranking formula + explanations + tests
6. FastAPI routes + Typer CLI
7. Stage 6 export (CSV/JSON) + integrity tests
8. Next.js UI (input, progress, results table, export buttons, data-source banner)
9. Compliance audit, demo run for `"K12 B2B Sales"`, fill `TECHNICAL_NOTE.md`, polish README

## Definition of done
All acceptance criteria in `PRD.md` §10 pass, `python -m cli audit` is clean, tests green, `TECHNICAL_NOTE.md` completed, demo script runs end to end.
