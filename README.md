# LinkedIn School Influencer Discovery Tool (EDXSO)

Turns a phrase (default `"K12 B2B Sales"`) into a ranked, explainable list of people engaging with relevant LinkedIn posts, with full post-to-commenter traceability and CSV/JSON export.

**Compliance first:** this project never scrapes LinkedIn. Data comes through a pluggable `DataProvider`: a compliant third-party API, user-supplied post URLs + comment exports, or a clearly labeled synthetic test dataset.

## Workflow
Phrase Input → Post Discovery (5 posts) → Commenter Extraction (deduplicated) → AI Analysis (embeddings + structured LLM) → Ranking → Results and Export.

## Deliverables map
| Deliverable | File |
|---|---|
| Requirements | `PRD.md` |
| Claude Code instructions | `CLAUDE.md`, `.claude/agents/`, `.claude/skills/` |
| Technical brief | `TECHNICAL_NOTE.md` |
| Config template | `.env.example` |
| Kickoff prompt for Claude Code | `STARTER_PROMPT.md` |
| App | `backend/` (FastAPI + CLI), `frontend/` (Next.js) |

## Quickstart
```
cp .env.example .env            # keep DATA_MODE=test for the demo
cd backend && python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
cd frontend && npm install && npm run dev
python -m cli run --phrase "K12 B2B Sales" --mode test
python -m cli audit && pytest -q
```

## Data modes
`test` (labeled synthetic data) · `supplied` (your URLs + comment export) · `api` (compliant provider via `.env`).

## Schema and deployment
SQLite schema is defined in `PRD.md` §6 (and exported to `docs/schema.md` during build). Deploy the backend and frontend (e.g., Render/Railway + Vercel) for a live URL, or rely on the local quickstart above.

## Assignment traceability
See `docs/ASSIGNMENT_TRACEABILITY.md` for a requirement-by-requirement map to the EDXSO brief.

## Status
Blueprint stage. Build with Claude Code by following `STARTER_PROMPT.md`.
