# Technical Note

## 1. System Architecture

Next.js polls FastAPI every 1.5 seconds during a run and shows input, discovery, extraction, analysis, ranking, and results/export. FastAPI and Typer share one orchestrator keyed by a SQLite run ID. Ingestion, analysis, and ranking commit together. On failure, data rolls back and the run retains the failed stage and a safe error. Jobs and live progress are process-local, not a durable queue. `DataProvider` is the only post and comment input. CSV exports one row per comment link; JSON groups the same links under both commenters and posts.

## 2. Data Retrieval and LinkedIn API Limitations

The tool does not scrape, sign in to, or call LinkedIn. Use lawfully supplied JSON/CSV exports (`SUPPLIED`) or an authorized, licensed vendor (`API`). The development dataset is fictional and always labeled `LABELED_TEST_DATASET`. `phrase_match` uses `exact|variant|none` rather than the PRD's `semantic` label: the adapters recognize case and hyphen variants, and discovery excludes unmatched posts. Runs warn when fewer posts are available or retrieved comment counts fall below reported counts.

## 3. AI/ML Ranking Method

The configured embedding endpoint embeds sanitized headlines and excerpts (at most 50 inputs per request); the calibration used `gemini-embedding-001`. Valid complete indices determine embedding order; index-free responses are read in input order. Count and dimensions are validated. The configured OpenAI-compatible chat classifies sanitized profile text into Pydantic-validated persona, signals, and verified evidence. The contrastive margin is the maximum cosine across eight persona anchors and one school-ecosystem anchor minus the maximum across six generic non-school anchors. Anchors and profiles are cached within the run.

| Component | Stored points |
| --- | --- |
| Persona fit | `50 × (0.6 × LLM persona score + 0.4 × normalized contrast) × role confidence` |
| Multi-school reach | `30 × [0, 0.4, 0.75, 1][reach level]` |
| Engagement depth | `20 × (0.6 × repeat + 0.4 × comment substance)` |

Normalize with `clamp((margin − 0.05) / 0.50, 0, 1)`. The denominator is a fixed broad span. The cutoff was selected from 0, 0.05, and 0.10 using only [20 separate synthetic calibration profiles](backend/data/calibration/profiles.json): 15/20, 18/20, and 13/20 correct, respectively. The positive margins ranged 0.013–0.111 and the negatives −0.078–0.047, so they overlap. The demo fixture is not used to set these parameters. This calibration is not evidence of real-world accuracy or transferable across embedding models.

Held-out test run (all 50 commenters; min/median/max): persona cosine `0.52887/0.60373/0.82201`, non-school cosine `0.56483/0.62152/0.73188`, margin `−0.15814/−0.00396/0.15050`. Among the 14 named relevance cases, positive margins ranged `0.04562–0.15050` and negatives `−0.15814–0.00035`; the fixed cutoff got 13/14 right. The other 36 are included in the distribution statistics, not treated as labeled examples for accuracy. The semantic advisor, keyword-stuffed vendor, and furniture technician had margins `0.09935`, `0.00035`, and `−0.01228`; their provisional ranks were 29, 37, and 38.

For `D` distinct posts and `N` posts in the run, `repeat=(D-1)/(N-1)` when `N>1`, otherwise 0. The total is the sum rounded to two decimals; ties use distinct posts, then name, then stable identity. Review fallback uses only `20 × normalized contrast` for provisional persona fit and repeat engagement, with no reach or comment substance. Explanations cite stored text; the optional model selects a verified citation without adding facts.

Chat uses batches of at most five, with one request in flight per process. Chat and embedding timeouts are 12 and 60 seconds, respectively, shortened by the run deadline. Retries use bounded exponential backoff with jitter and honor longer valid `Retry-After` values within the budget. If a fallback is configured, two consecutive primary transport/5xx failures open the primary circuit for that run and switch to the fallback; otherwise, and on the fallback, retryable failures use up to five retries. A 401, 403, or 404 opens the chat circuit immediately. Chat accepts fenced JSON, handles response-format rejection per provider, and makes one repair request for malformed output. Validated classifications and malformed-output review outcomes are cached per commenter input; temporary service failures are not. Embedding failure can still stop Stage 4.

## 4. Privacy and Data Protection

Adapters remove emails and phone numbers from headlines and comment text and cap stored excerpts at 280 characters. Model inputs omit display names and profile links as fields. The run-scoped cache stores validated results and embeddings, not request or response bodies. Deleting a run cascades to its data and cache. Until purge is scheduled externally, apply `RETENTION_DAYS` with `python -m cli purge` or `POST /api/purge`. Keep credentials in the ignored `.env` and use endpoints authorized to process the input.

## 5. Limitations

Coverage depends on the supplied export or vendor response. A reported count can surface missing comments but cannot recover them. Regex redaction is not anonymization. Missing profile URLs are flagged even when a vendor ID is available; name/headline matching can merge or split identities incorrectly. Scores estimate relevance, not verified roles or relationships. New exports carry run-level `analysis_quality` and per-commenter `analysis_status`. `unclassified` means the chat classification was unavailable, not that the person is irrelevant. The single-call primary diagnostic timed out. The subsequent capped test run encountered HTTP 429 from chat and completed in 89.56 seconds and eight calls, with 50/50 needing review. No fallback credential was configured, so live hybrid acceptance is blocked. Tests mock the fallback and the licensed vendor; no real dataset was supplied for this delivery.

## 6. Local Setup

Use the [README](README.md) to migrate SQLite, start FastAPI on port 8000 and Next.js on 3000, and configure the root `.env`. Tests require no network or keys. For a labeled demo, run `python -m cli run --phrase "K12 B2B Sales" --mode test --export-dir ./exports` from `backend/`, or choose test mode in the UI. See the [demo script](docs/DEMO.md) for the walkthrough.
