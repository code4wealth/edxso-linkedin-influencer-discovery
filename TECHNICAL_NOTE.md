# Technical Note

## 1. System Architecture

The FastAPI and Typer interfaces share one orchestrator keyed by a SQLite run ID. Ingestion, analysis, and ranking commit together. On failure, data rolls back and the run keeps the failed stage and a safe error. API jobs and live progress are process-local, not a durable queue. `DataProvider` is the only post and comment input. CSV exports one row per comment link; JSON groups the same links under both commenters and posts. Scores, source labels, and traceability come from the persisted snapshot.

## 2. Data Retrieval and LinkedIn API Limitations

The tool does not scrape, sign in to, or call LinkedIn. Use lawfully supplied JSON/CSV exports (`SUPPLIED`) or an authorized, licensed vendor (`API`). The development dataset is fictional and always labeled `LABELED_TEST_DATASET`. `phrase_match` uses `exact|variant|none` rather than the PRD's `semantic` label: the adapters recognize case and hyphen variants, and discovery excludes unmatched posts. Runs warn when fewer posts are available or retrieved comment counts fall below reported counts.

## 3. AI/ML Ranking Method

Embeddings use sanitized headlines and comment excerpts. The maximum cosine against eight persona anchors and a school-ecosystem anchor is combined with Pydantic-validated classification and evidence. Invalid classification is retried once, then falls back to a `needs_review` score. The [ranking spec](docs/specs/ranking.md) defines the deterministic 50/30/20 points for persona fit, multi-school reach, and engagement. Explanations cite stored text; the optional model can select an existing citation but cannot add facts.

## 4. Privacy and Data Protection

Adapters remove emails and phone numbers from headlines and comment text and cap stored excerpts at 280 characters. Model inputs omit display names and profile links as fields. The run-scoped cache stores validated results and embeddings, not request or response bodies. Deleting a run cascades to its data and cache. Until purge is scheduled externally, apply `RETENTION_DAYS` with `python -m cli purge` or `POST /api/purge`. Keep credentials in the ignored `.env` and use endpoints authorized to process the input.

## 5. Limitations

Coverage depends on the supplied export or vendor response. A reported count can surface missing comments but cannot recover them. Regex redaction is not anonymization. Missing profile URLs are flagged even when a vendor ID is available; name/headline matching can merge or split identities incorrectly. The scores are outreach relevance estimates, not verified roles or relationships. Vendor API and model tests are mocked. The results UI and final demo remain future work.

## 6. Local Setup

From `backend/`, use Python 3.12+ in a virtual environment, then run `python -m pip install -e ".[dev]"`, `python -m alembic upgrade head`, and `python -m pytest -q`. Tests require no network or keys. To run with model endpoints, copy `.env.example` to the repository root as `.env`, configure the model and embedding settings, then run `python -m cli run --phrase "K12 B2B Sales" --mode test`. See the [README](README.md) for provider settings.
