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
| `api` | `ApiProvider` | Compliant third-party LinkedIn data API, configured in `.env` (base URL, key, endpoint mapping). Disabled if unconfigured. |
| `supplied` | `SuppliedProvider` | User supplies post URLs plus exported/supplied comment payloads (JSON/CSV file or upload). |
| `test` | `TestProvider` | Synthetic dataset labeled `DATA_SOURCE: LABELED_TEST_DATASET`. Zero real identities. |

Prohibited: scraping, Playwright/Selenium, login/cookie automation, CAPTCHA bypass, rate-limit evasion. A CLI `audit` command and the compliance agent enforce this.

## 4. Target personas (relevance anchors)
School/education consultants and advisors; former Principals; School Directors; School Owners; Trustees/Board members; EdTech/education entrepreneurs; school network/chain operators; professionals working across multiple schools (e.g., regional heads, cluster leads); and people with relationships with school decision-makers (partnership managers, association/conference organizers, long-standing school-facing connectors). (Source: assignment brief, 'Target People'.) Full anchor descriptions: `.claude/skills/k12-persona-ranking/SKILL.md`.

## 5. Workflow stages

### Stage 1 — Phrase Input
- UI text box + CLI `--phrase`. Default `"K12 B2B Sales"`. Mode selector (`api|supplied|test`). Validate: 3–120 chars, trimmed.
- Creates a `runs` row (status `running`, data_source recorded).

### Stage 2 — Post Discovery
- Provider returns 5 recent posts for the phrase (configurable `POSTS_PER_RUN`, default 5).
- Each: URL, author name, date, short snippet (<=300 chars).
- Posts must actually contain the phrase (or a close semantic variant, flagged `phrase_match: exact|semantic`); sort by date and take the 5 most recent.
- Fewer than 5 available → proceed, record a warning on the run. Never pad with fake posts.

### Stage 3 — Commenter Extraction
- Retrieve all commenters across the posts via provider.
- Deduplicate across posts into one `commenters` row; create one `post_comment_links` row per (post, comment).
- Preserve comment excerpt and timestamp per link.
- Completeness: providers report `comment_count_reported` per post where available; store `comments_retrieved`. If retrieved < reported (pagination limit, replies not fetched), add a run warning naming the post. Include replies if the provider supplies them.
- Profile URL is a required deliverable field: records lacking one are kept but flagged `weak_identity` and shown as 'profile URL unavailable'.

### Stage 4 — AI Analysis
- Per unique commenter, build a profile text (headline, role/org hints, location hints, comment excerpts).
- **Embeddings:** embed profile text; cosine-similarity against persona anchor embeddings and a "school ecosystem" anchor.
- **Structured LLM classification** (JSON, schema in skill): role, organization, location, persona label, school-ecosystem signals (school mentions, multi-school indicators, ed-sector keywords), confidence, evidence quotes.
- Not keyword-only: keywords may be features, never the sole decision.

### Stage 5 — Ranking
Deterministic formula over structured inputs (0–100):

| Component | Weight | Definition |
|---|---|---|
| Persona Fit | 50 | `0.6 * llm_persona_score + 0.4 * embedding_similarity` (each normalized 0–1), scaled by role confidence |
| Multi-School Reach | 30 | Level 0–3 from LLM (single school / org with several / network / cross-school advisor) mapped to 0, .4, .75, 1.0 |
| Engagement Depth | 20 | `0.6 * (distinct_posts-1)/(N_posts-1) + 0.4 * comment_substance` (substance 0–1 from LLM) |

`total = 50*PF + 30*MSR + 20*ED`. Ties broken by distinct posts, then name. Each person gets a 1–2 sentence explanation grounded in evidence fields. Store all component scores.

### Stage 6 — Results and Export
- UI table: rank, name, role, org, location, persona, score, explanation, posts engaged (expandable links to post URLs).
- Export CSV (one row per commenter-post link, with commenter columns repeated) and JSON (nested: posts → commenters, plus commenters → posts). Both include `data_source`, `run_id`, `phrase`, `generated_at`.

## 6. SQLite schema (SQLAlchemy models)
```
runs(id PK, phrase, data_source, mode, status, warnings_json, config_json, created_at, finished_at)
posts(id PK, run_id FK, url, author_name, posted_at, snippet, provider_ref, UNIQUE(run_id, url))
commenters(id PK, run_id FK, identity_key, profile_url, display_name, headline,
           role, organization, location, persona_label, signals_json, evidence_json,
           embedding_similarity, llm_persona_score, multi_school_level, comment_substance,
           persona_fit, multi_school_reach, engagement_depth, total_score, rank,
           explanation, weak_identity BOOL, needs_review BOOL, is_test_record BOOL,
           UNIQUE(run_id, identity_key))
post_comment_links(id PK, run_id FK, post_id FK, commenter_id FK,
                   comment_excerpt, commented_at, comment_hash,
                   UNIQUE(post_id, commenter_id, comment_hash))
```
Indexes on `run_id`, `commenters.total_score`, `post_comment_links.commenter_id`.

## 7. API endpoints (FastAPI)
- `GET /health`
- `GET /api/providers` — available modes and config status
- `POST /api/runs` — body `{phrase, mode, posts_per_run?}`; runs pipeline (background task) → `{run_id}`
- `POST /api/runs/{id}/supplied` — upload supplied payload (mode `supplied`)
- `GET /api/runs` / `GET /api/runs/{id}` — status, stage progress, warnings
- `GET /api/runs/{id}/posts`
- `GET /api/runs/{id}/commenters?min_score=&persona=&limit=` — ranked
- `GET /api/runs/{id}/export.csv` and `/export.json`
- `DELETE /api/runs/{id}` — purge run data

## 8. CLI (Typer)
```
cli run --phrase "K12 B2B Sales" --mode test|supplied|api [--posts 5] [--supplied-file PATH] [--top 25] [--export-dir ./exports]
cli export --run-id ID --format csv|json|both --out DIR
cli list-runs
cli purge --run-id ID | --older-than-days N
cli audit            # static compliance scan
```

## 9. Non-functional
Run completes < 2 min on test data. Idempotent re-runs. LLM calls cached by content hash. Clear errors when keys are missing. Logs never contain keys or full comment text.

## 10. Acceptance criteria — `"K12 B2B Sales"` demo
1. `cli run --phrase "K12 B2B Sales" --mode test` completes and prints a summary.
2. Exactly 5 posts stored (URL, author, date, snippet), labeled with test data source.
3. Commenters deduplicated: a seeded person who commented on 3 posts appears once with 3 links.
4. Every commenter has >=1 link; orphan check returns 0.
5. Each commenter has role, org, location (or explicit "unknown"), persona label, and signals from structured LLM JSON validated by Pydantic.
6. Ranking is reproducible from stored components; formula test passes; clear persona matches (e.g., a "multi-school network director") outrank irrelevant commenters (e.g., unrelated vendor).
7. A relevant person lacking obvious keywords still ranks well due to semantic signals (covered by a test fixture).
8. Every ranked person has a 1–2 sentence explanation citing real evidence.
9. UI shows table, data-source banner, expandable post links, and export buttons; CSV and JSON download and pass the integrity checks in `export-and-demo-check`.
10. `cli audit` finds no scraping libraries, LinkedIn-domain fetches, or login automation.
11. `supplied` mode works with a sample file; `api` mode fails gracefully without keys.
12. Each post shows `phrase_match`; the 5 posts are the most recent available.
13. Per-post completeness reported (`comments_retrieved` vs `comment_count_reported`), with warnings when incomplete.
14. Persona set includes decision-maker connectors; a fixture covers one.
15. `TECHNICAL_NOTE.md` is completed and the demo script runs in 5–10 minutes.

## 10b. Real data vs test data (important)
The brief requires 'only real, lawfully accessed data, or a clearly labelled test dataset. No fabricated profiles.' The synthetic dataset is therefore a fallback for development and offline demos only. For the strongest submission, the final demo should run in `supplied` or `api` mode on 5 real posts for "K12 B2B Sales" whose URLs and comment exports were obtained lawfully (provider with proper terms, or manually exported/supplied by the user). The UI banner always states which mode is active.

## 11. Deliverables map
Working MVP (live URL if deployed, otherwise clear local setup), GitHub repo (source, README, dependencies, configuration, schema), 5–10 minute demo, short technical note (architecture, data retrieval, AI/ML method, ranking logic, limitations, setup), app (UI + CLI), repo, `README.md`, `TECHNICAL_NOTE.md`, exported CSV/JSON from the demo run, demo walkthrough.
