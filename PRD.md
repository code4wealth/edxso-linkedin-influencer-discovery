# PRD — LinkedIn School Influencer Discovery Tool (EDXSO)

## 1. Purpose
EDXSO does K-12 outreach. People who comment on LinkedIn posts about K-12 B2B sales are warm, relevant leads and potential "school influencers". This tool turns a phrase into a ranked, explainable list of such people, with full traceability to the posts they engaged with.

## 2. Scope and non-goals
**In scope:** the 6-stage workflow, a pluggable compliant data layer, hybrid AI ranking, UI + CLI, CSV/JSON export, technical note.
**Out of scope:** scraping LinkedIn in any form, auto-messaging/connection requests, storing private contact data, production auth/multi-tenant.

## 3. Data access and compliance
LinkedIn offers no public API for phrase-based post search or comment extraction. The system therefore NEVER touches linkedin.com directly. Data comes only via `DataProvider` implementations:

| Mode | Provider | Description |
|---|---|---|
| `api` | `ApiProvider` | Authorized licensed vendor, configured in `.env` (base URL, key, endpoint mapping). Disabled if unconfigured. |
| `supplied` | `SuppliedProvider` | User supplies post URLs plus exported/supplied comment payloads (JSON/CSV file or upload). |
| `test` | `TestProvider` | Synthetic dataset labeled `DATA_SOURCE: LABELED_TEST_DATASET`. Zero real identities. |

Prohibited for LinkedIn access: scraping, browser or login automation, cookie reuse, CAPTCHA bypass, and rate-limit evasion. The CLI `audit` and adapter tests check the app's data boundaries.

Choose a licensed provider or customer-supplied exports for production after reviewing terms, processing permissions, coverage, and costs.

## 4. Target personas (relevance anchors)
School/education consultants and advisors; former principals; school directors and owners; trustees/board members; education entrepreneurs; school network/chain operators; professionals working across multiple schools; and people with relationships with school decision-makers (for example, partnership managers and association organizers). See the [persona anchors](backend/app/llm/prompts.py).

## 5. Workflow stages

### Stage 1 — Phrase Input
- UI text box and CLI `--phrase`, default `"K12 B2B Sales"`. Normalize whitespace; require 3–120 characters and at least two letters or digits.
- Create a run with the provider's provenance. API runs start `queued`, or `awaiting_data` for a supplied run without inline data or a configured file selection.

### Stage 2 — Post Discovery
- Provider returns 5 recent posts for the phrase (configurable `POSTS_PER_RUN`, default 5).
- Each: URL, author name, date, short snippet (<=300 chars).
- Label each snippet using the strongest applicable `phrase_match`: `exact` (literal phrase), `variant` (case, dash, or whitespace normalization), `tokens_all` (all meaningful search terms), `tokens_partial` (some), or `none`. Token matching ignores common function words and recognizes terms in compound hashtags.
- Sort by date and keep up to the configured limit. Supplied and API results stay eligible at every match level; warn when selected posts have `tokens_partial` or `none`. Test runs exclude `none`.
- When no selected post matches, complete with a clear message in the CLI, API, and UI. Retain supplied or API source records and skip analysis, ranking, and ranked exports. When matches and non-matches coexist, analyze commenters from every retained post. Ranking remains specific to K–12 outreach.
- When fewer posts are available than requested, proceed with a warning. Never pad the results.

### Stage 3 — Commenter Extraction
- Retrieve the comments and replies available from the selected provider.
- Deduplicate across posts into one `commenters` row; create one `post_comment_links` row per (post, comment).
- Preserve comment excerpt and timestamp per link.
- Compare `comments_retrieved` with nullable `comment_count_reported` (alias `expected_comment_count`). Flag differences; missing totals and uncertain pagination leave completeness unverified.
- Keep records with missing profile URLs and expose `profile_link_missing`. Deduplicate by normalized URL, then provider ID, then name and headline; mark only the last case as `weak_identity`.

### Stage 4 — AI Analysis
- Per unique commenter, build model inputs from sanitized headlines and comment excerpts. Chat also receives short post snippets for context. Model requests omit name and profile URL fields. Preserve supplied public profile facts where available.
- Compare profile text against K–12 and non-school anchors with embeddings or local TF-IDF. Use one similarity method per run.
- Validate structured chat classification against [`schemas/analysis.py`](backend/app/schemas/analysis.py), ground evidence in the input, and leave unsupported profile facts unknown.
- `auto` falls back independently to grounded rules and local similarity. Reduced-quality results are provisional; unusable chat marks rows for review. `local_only` disables all model requests. Record `llm+embedding`, `llm+local`, `rules+embedding`, or `rules+local` for each commenter; a run with different methods records `mixed` and the methods used.

### Stage 5 — Ranking
Deterministic formula over structured inputs (0–100):

| Component | Weight | Definition |
|---|---|---|
| Persona Fit | 50 | Blend 60% role fit and 40% similarity. With embeddings, role confidence scales the blend. With local TF-IDF, confidence scales only the role term; local similarity can contribute independently. |
| Multi-School Reach | 30 | Map evidenced level 0–3 to `0, .4, .75, 1.0`. |
| Engagement Depth | 20 | `0.6 * repeat + 0.4 * comment_substance`; repeat uses distinct posts with a substantive excerpt and is independent of persona. Only the best excerpt on each post counts. |

`total = 50*PF + 30*MSR + 20*ED`. Store the component points and round the total to two decimals. Break ties by distinct posts, name, and stable identity. Explain the score with source evidence where available. The outreach gate is ≥75; dashboard display bands are ≥80, 50 to <80, and <50, with separate provisional indicators. See the [ranking spec](docs/specs/ranking.md).

### Stage 6 — Results and Export
- UI table: rank, name, role, org, location, persona, score, explanation, posts engaged (expandable links to post URLs).
- Export CSV (one row per retained comment link plus post-only rows for posts with zero links) and JSON (the same links nested under posts and under commenters). Both carry provenance, run metadata, post match and completeness fields, and commenter `evidence_level`, which is also displayed in the UI.

## 6. SQLite schema (SQLAlchemy models)
See the [migration-derived schema](docs/schema.sql) and [architecture](docs/ARCHITECTURE.md). The run owns posts, commenters, links, and model cache. Composite foreign keys keep each comment link within its run.

## 7. API endpoints (FastAPI)
- `GET /health`
- `GET /api/providers` — available modes and config status
- `POST /api/runs` and `POST /api/discover` — body `{phrase?, mode, posts_per_run?, supplied_data?, use_configured_supplied_file?}`; returns `202` with `{run_id}`.
- `POST /api/runs/{id}/supplied` — upload JSON to a run in `awaiting_data`; returns `202`.
- `GET /api/runs` / `GET /api/runs/{id}` — status, stage progress, warnings
- `GET /api/runs/{id}/posts`
- `GET /api/runs/{id}/commenters?min_score=&persona=&limit=` — ranked
- `GET /api/runs/{id}/export.csv`, `GET /api/runs/{id}/export.json`, or `GET /api/runs/{id}/export?format=csv|json` — completed ranked snapshot.
- `DELETE /api/runs/{id}` — purge one inactive run. `POST /api/purge` — apply retention or an `older_than_days` override.

## 8. CLI (Typer)
```
cli run --phrase "K12 B2B Sales" --mode test|supplied|api [--posts 5] [--supplied-file PATH] [--top 25] [--export-dir ./exports]
cli run --resume ID [--top 25] [--export-dir ./exports]
cli export --run-id ID --format csv|json|both --out DIR
cli list-runs
cli purge --run-id ID | --older-than-days N
cli audit            # static compliance scan
```

## 9. Non-functional
Target under 2 minutes on the test fixture. New executions create separate runs. Resume updates the existing run and retries only review rows. Model results are cached by content hash within the run. A missing model key allows local fallback; an unconfigured data provider returns a clear error. Logs omit keys and full comment text.

## 10. Acceptance criteria — `"K12 B2B Sales"` demo
1. `cli run --phrase "K12 B2B Sales" --mode test` completes and prints a summary.
2. Exactly 5 posts stored (URL, author, date, snippet), labeled with test data source.
3. Commenters deduplicated: a seeded person who commented on 3 posts appears once with 3 links.
4. Every commenter has >=1 link; orphan check returns 0.
5. Each commenter has role, org, location (or explicit "unknown"), persona label, and signals from structured LLM JSON validated by Pydantic.
6. Ranking is reproducible from stored components; formula test passes; clear persona matches (e.g., a "multi-school network director") outrank irrelevant commenters (e.g., unrelated vendor).
7. A relevant person lacking obvious keywords still ranks well due to semantic signals (covered by a test fixture).
8. Every ranked person has a 1–2 sentence explanation citing real evidence.
9. UI shows table, data-source banner, expandable post links, and export buttons; CSV and JSON downloads pass the [export integrity tests](backend/tests/test_export_integrity.py).
10. `cli audit` finds no scraping libraries, LinkedIn-domain fetches, or login automation.
11. `supplied` mode works with a sample file; `api` mode fails gracefully without keys.
12. Each post shows `phrase_match`; the 5 posts are the most recent eligible records available in the selected source.
13. Per-post completeness reported (`comments_retrieved` vs `comment_count_reported`), with warnings when incomplete.
14. Persona set includes decision-maker connectors; a fixture covers one.
15. `TECHNICAL_NOTE.md` is completed and the demo script runs in 5–10 minutes.

## 10b. Real data vs test data (important)
The brief requires real, lawfully accessed data or a clearly labeled test dataset. The public walkthrough uses `LABELED_TEST_DATASET` on screen and can run offline. Criterion 5 requires the separate model-backed test run, recorded in the [technical note](TECHNICAL_NOTE.md#earlier-model-backed-synthetic-run--labeled_test_dataset).

The private `SUPPLIED` run for `K12 B2B Sales` had 5 posts, 55 comment links, and 43 unique commenters. After resume, all 43 used `llm+embedding`, `analysis_quality=full`, and 0 needed review. Public documentation reports aggregates only. This is evidence of model coverage; there is no labeled accuracy evaluation for the real sample. The UI banner always states which source is active.

## 11. Deliverables map
Working MVP (live URL if deployed, otherwise clear local setup), GitHub repo (source, README, dependencies, configuration, schema), 5–10 minute demo, short technical note (architecture, data retrieval, AI/ML method, ranking logic, limitations, setup), app (UI + CLI), repo, `README.md`, `TECHNICAL_NOTE.md`, exported CSV/JSON from the demo run, demo walkthrough.
