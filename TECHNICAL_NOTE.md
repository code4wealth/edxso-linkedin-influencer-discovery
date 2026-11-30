# Technical Note

## 1. System Architecture

Next.js polls FastAPI every 1.5 seconds during a run and shows input, discovery, extraction, analysis, ranking, and results/export. FastAPI and Typer share one orchestrator keyed by a SQLite run ID. Ingestion, analysis, and ranking commit together. On failure, data rolls back and the run retains the failed stage and a safe error. Jobs and live progress are process-local, not a durable queue. `DataProvider` is the only post and comment input. CSV exports one row per comment link; JSON groups the same links under both commenters and posts.

## 2. Data Retrieval and LinkedIn API Limitations

The tool does not scrape, sign in to, or call LinkedIn. Use lawfully supplied JSON/CSV exports (`SUPPLIED`) or an authorized, licensed vendor (`API`). The development dataset is fictional and always labeled `LABELED_TEST_DATASET`. `phrase_match` uses `exact|variant|none` rather than the PRD's `semantic` label: the adapters recognize case and hyphen variants, and discovery excludes unmatched posts. Runs warn when fewer posts are available or retrieved comment counts fall below reported counts.

## 3. AI/ML Ranking Method

`gemini-embedding-001` embeds sanitized headlines and excerpts (at most 50 inputs per request). `gemini-3.8-flash` classifies sanitized profile text into Pydantic-validated persona, signals, and verified evidence. The embedding score uses the maximum cosine across eight persona anchors and one school-ecosystem anchor.

| Component | Stored points |
| --- | --- |
| Persona fit | `50 × (0.6 × LLM persona score + 0.4 × normalized cosine) × role confidence` |
| Multi-school reach | `30 × [0, 0.4, 0.75, 1][reach level]` |
| Engagement depth | `20 × (0.6 × repeat + 0.4 × comment substance)` |

Normalize cosine with `clamp((max_cosine - LOW) / (HIGH - LOW), 0, 1)`. `LOW=0.15` and `HIGH=0.65` are placeholders, not calibrated on labeled real data. For `D` distinct posts per person and `N` posts in the run, `repeat=(D-1)/(N-1)` when `N>1`, otherwise 0. The total is the sum rounded to two decimals; ties use distinct posts, then name, then stable identity. Review fallback uses `50 × normalized cosine` for persona fit, no reach, and zero comment substance. Explanations cite stored text; the optional model selects a verified citation without adding facts. See the [ranking spec](docs/specs/ranking.md).

One model request at a time per process, with a 60-second per-request timeout shortened by the test-run deadline. Transport failures and HTTP 429/500/502/503/504 retry up to five times with 2/4/8/16/32-second backoff, using longer valid `Retry-After` values unless the deadline or call cap intervenes. Chat strips JSON fences, falls back to prompt-only JSON when the response-format hint is rejected, and makes one repair request for invalid output. Failed chat classifications are flagged and warned, not fatal; an embedding failure can still stop Stage 4. Validated results and malformed-output review outcomes are cached by content hash; temporary service failures are not.

## 4. Privacy and Data Protection

Adapters remove emails and phone numbers from headlines and comment text and cap stored excerpts at 280 characters. Model inputs omit display names and profile links as fields. The run-scoped cache stores validated results and embeddings, not request or response bodies. Deleting a run cascades to its data and cache. Until purge is scheduled externally, apply `RETENTION_DAYS` with `python -m cli purge` or `POST /api/purge`. Keep credentials in the ignored `.env` and use endpoints authorized to process the input.

## 5. Limitations

Coverage depends on the supplied export or vendor response. A reported count can surface missing comments but cannot recover them. Regex redaction is not anonymization. Missing profile URLs are flagged even when a vendor ID is available; name/headline matching can merge or split identities incorrectly. Scores estimate relevance, not verified roles or relationships. In the live synthetic smoke run, every chat classification needed review; a bounded follow-up returned HTTP 503 twice. The embedding-only run produced exports but did not validate the live semantic/vendor rank separation. Tests mock models and the licensed vendor; no real dataset was supplied for this delivery.

## 6. Local Setup

Use the PowerShell instructions in the [README](README.md) to migrate SQLite, start FastAPI on port 8000 and Next.js on 3000, and configure the root `.env`. Tests require no network or keys. For a labeled demo, run `python -m cli run --phrase "K12 B2B Sales" --mode test --export-dir ./exports` from `backend/`, or choose test mode in the UI. See the [demo script](docs/DEMO.md) for the walkthrough.
