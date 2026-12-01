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

For `D` distinct posts and `N` posts in the run, `repeat=(D-1)/(N-1)` when `N>1`, otherwise 0. The total is the sum rounded to two decimals; ties use distinct posts, then name, then stable identity. Review fallback uses only `20 × normalized contrast` for provisional persona fit and repeat engagement, with no reach or comment substance. Non-`other` personas require a verbatim source quote; without one they are reduced to `other` with zero role confidence, LLM fit, and reach. The prompt requires the quote to state the function explicitly, while code verifies its presence in the source. Explanations cite the original text and report computed score or observed engagement facts, without interpreting the quote. The optional model selects a verified citation without adding facts.

Chat uses batches of at most five, with one request in flight per process. Chat and embedding timeouts are 12 and 60 seconds, respectively, shortened by the run deadline. Retries use bounded exponential backoff with jitter and honor longer valid `Retry-After` values within the budget. If a fallback is configured, two consecutive primary transport/5xx failures switch to it; otherwise, and on the fallback, retryable failures use up to five retries. A 401, 403, or 404 opens the chat circuit immediately. Chat accepts fenced JSON and can retry without the JSON format hint if rejected. Groq GPT-OSS uses low reasoning effort, excludes reasoning text, and reserves 4,096 completion tokens, raised to 8,192 for one repair after a truncated or empty answer. Malformed JSON also gets one repair. Validated classifications and malformed-output review outcomes are cached per commenter input; temporary service failures are not. Embedding failure can still stop Stage 4.

## 4. Privacy and Data Protection

Adapters remove emails and phone numbers from headlines and comment text and cap stored excerpts at 280 characters. Model inputs omit display names and profile links as fields. The run-scoped cache stores validated results and embeddings, not request or response bodies. Deleting a run cascades to its data and cache. Apply `RETENTION_DAYS` with an externally scheduled `python -m cli purge` or `POST /api/purge`; neither deletes downloaded exports or backups. Keep credentials in the ignored `.env`. Before production, document lawful collection, obtain consent where required, and confirm vendor, model-processing, retention, and recording permissions. Add authentication, access controls, a durable queue, and auditable retention before any shared deployment.

## 5. Limitations

Coverage depends on the supplied export or vendor response. A reported count can surface missing comments but cannot recover them. Regex redaction is not anonymization. Missing profile URLs are flagged even when a vendor ID is available; the fixture deliberately seeds this as Test Persona 017 (`weak_identity`). Name/headline matching can merge or split identities incorrectly. Scores estimate relevance, not verified roles or relationships. Exports carry run-level `analysis_quality` and per-commenter `analysis_status`. `unclassified` means the chat classification was unavailable, not that the person is irrelevant. No named organisation or location was identified in the 50 distinct people’s fixture headlines or comments; an offline regression confirms both fields persist when explicitly present in the supplied text. No real dataset was supplied; licensed vendor operation and real-data quality remain unverified.

Before the evidence-rule update, Groq classified 50/50 in 102.49 seconds and 19 calls, with 47 roles, no organisations or locations, and ranks #8/#42/#43 for the semantic advisor, keyword vendor, and furniture technician. Seven rate limits recovered.

The single post-change Windows clone rerun (`e773670a-c5dc-4d1b-b6ef-b23625749d35`, `LABELED_TEST_DATASET`) produced 5 posts, 50 commenters, and 76 links in 112.10 seconds and 18/30 calls. Gemini embeddings returned two HTTP 200s; Groq GPT-OSS 120B returned eight valid `stop` completions, seven HTTP 429s, and one connection timeout. It reached 40 classified and 10 needing review (`partial`), below the 45/50 gate. Populated role/organisation/location counts were 19/0/0. Persona counts: 31 `other`, three `consultant_advisor`, one each `school_director_owner`, `decision_maker_connector`, `network_operator`, `former_principal`, `edtech_entrepreneur`, and `trustee`, and 10 `unclassified`. Reach levels 0/1/2/3/unknown: 32/3/5/0/10. Advisor 009 ranked #4, vendor 013 #43, and furniture technician 014 #37. All nine non-`other` classifications had a verified quote; all 31 `other` explanations cited the source headline.

The five reviewed records cited the headlines below in both runs. Confidence is the stored role-confidence value, not an accuracy estimate. Four labels changed to `other`; the quote check alone cannot establish that 008 is an advisor.

| Test persona and quoted headline (both runs) | Before: persona (confidence) | Rerun: persona (confidence) |
| --- | --- | --- |
| 008 — “Education partnerships and events coordinator” | `consultant_advisor` (0.84) | `consultant_advisor` (0.90), #8; the quote supports partnerships, not necessarily advisory work. |
| 016 — “Training coordinator for campus staff” | `multi_school_professional` (0.95) | `other` (0.60), #10; the quote does not establish multiple schools. |
| 019 — “Literacy programme facilitator” | `school_director_owner` (0.90) | `other` (0.50), #19; the quote does not establish ownership or directorship. |
| 023 — “Campus programme assistant” | `multi_school_professional` (0.40) | `other` (0.60), #11; the quote does not establish multiple schools. |
| 025 — “General services coordinator” | `multi_school_professional` (0.40) | `other` (0.60), #16; the quote does not establish school work or reach. |

Additional verified comment excerpts in the rerun (truncated): 016, “I coordinate short practice sessions after a…”; 019, “I would ask, "What worked?" Next: show…”; these indicate participation, not formal reach or ownership. Review the negative reason as well as the citation: 025's general-services headline does not by itself establish that the work is education-adjacent, although the model chose that reason.

The single resume of `e773670a-c5dc-4d1b-b6ef-b23625749d35` recovered all 10 review rows with two Groq calls and no request errors. The run now has 50 classified and zero needing review; populated role/organisation/location counts are 24/0/0. The semantic advisor is #4, the keyword vendor #49, and the furniture technician #38. All 50 explanations cite stored source text, and both exports reconcile with SQLite. The stricter prompt applied only to the 10 review rows; the 40 previously completed classifications were retained.

## 6. Local Setup

Use the [README](README.md) to migrate SQLite, start FastAPI on port 8000 and Next.js on 3000, and configure the root `.env`. Tests require no network or keys. For a labeled demo, run `python -m cli run --phrase "K12 B2B Sales" --mode test --export-dir ./exports` from `backend/`, or choose test mode in the UI. See the [demo script](docs/DEMO.md) for the walkthrough.

The fresh Windows clone verified the README installs, migration, and the single bounded test-mode run above. On alternate local ports (the defaults were occupied), FastAPI health, the dashboard, and the saved run's posts, rankings, and both download endpoints responded successfully. CSV/JSON reconciled with SQLite and `python -m cli audit` passed all ten checks. This was a local smoke test, not a recorded demo or a real-data validation.
