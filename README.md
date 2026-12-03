# EDXSO LinkedIn School Influencer Discovery

[![CI](https://github.com/code4wealth/edxso-linkedin-influencer-discovery/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Find K–12 outreach leads in LinkedIn conversations and see the evidence behind every rank.** Enter a search phrase such as `K12 B2B Sales`, review up to five posts from an authorized source, and trace each ranked commenter back to their posts and excerpts. The Next.js dashboard and Typer CLI share one Python pipeline and SQLite database.

**Status:** Working local MVP. Try the clearly labeled synthetic demo without credentials. The app does not scrape LinkedIn, sign in, or send outreach messages.

[Quick start](#local-setup-windows-powershell) · [Architecture](#architecture) · [Workflow](#discovery-workflow) · [How ranking works](#how-ranking-works) · [Real-data run](#real-data-run) · [API and CLI](#api-and-cli)

## What you can do

| In the dashboard or CLI | What you get |
| --- | --- |
| **Discover posts and commenters** | Post match labels, source-reported counts where available, and one ranked row per resolved identity. |
| **Review outreach fit** | A 0–100 score, a target persona or `other`, a breakdown, and an explanation backed by source evidence. |
| **Check and share results** | Source links and excerpts in the dashboard, plus matching CSV and JSON downloads with provenance. |

The built-in `K12 B2B Sales` demo produces **5 fictional posts, 76 comment records, and 50 unique commenters**. Its offline results are marked provisional. See the [demo walkthrough](docs/DEMO.md) and the [technical note](TECHNICAL_NOTE.md#appendix-test-run-evidence) for verified results.

## Architecture

```mermaid
flowchart LR
    UI["Next.js dashboard"] --> API["FastAPI"]
    API --> Pipeline["Python pipeline"]
    CLI["Typer CLI"] --> Pipeline
    Sources["Synthetic fixture / supplied file / licensed API"] --> Provider["DataProvider"]
    Provider --> Pipeline
    Pipeline --- Analysis["Chat and embeddings / local fallback"]
    Pipeline --> Store[(SQLite)]
    Store --> Results["Ranked views and CSV / JSON"]
```

The dashboard starts and monitors runs through FastAPI. The CLI calls the same pipeline directly. Both read rankings and exports from the committed SQLite snapshot. See the [stage contracts and data relationships](docs/ARCHITECTURE.md) and the [migration-derived schema](docs/schema.sql).

## Discovery workflow

```mermaid
flowchart TD
    Input["1. Validate phrase and select data source"] --> Posts["2. Find eligible posts and label phrase matches"]
    Posts --> People["3. Extract comments, deduplicate people, and keep post links"]
    People --> Match{"Any retained post matches?"}
    Match -->|Yes| Analyze["4. Analyze roles, evidence, and similarity"]
    Match -->|No| Empty["Show no-match message and preserve available source records"]
    Analyze --> Rank["5. Rank by persona fit, school reach, and engagement"]
    Rank --> Output["6. Review the evidence and download CSV or JSON"]
```

## Data sources

| Mode | Data source | Input |
| --- | --- | --- |
| `test` | `LABELED_TEST_DATASET` | [Fictional fixture](backend/data/test_dataset/README.md), not real profiles. |
| `supplied` | `SUPPLIED` | Lawfully acquired JSON ([template](backend/data/supplied/template.json)), or `posts.csv` and `comments.csv` via CLI. URLs alone are not sufficient. |
| `api` | `API` | An authorized licensed vendor; disabled when unconfigured. |

The dashboard, CLI, API, and exports use the same source codes. API responses and exports also include a readable `data_source_label`. Provenance identifies how the data came into the app; it does not establish freshness or completeness on LinkedIn.

## Local setup (Windows PowerShell)

Quick start for the labeled demo: use Python 3.12+ and Node.js 20.9+. From the repository root:

```powershell
Set-Location backend
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:ANALYSIS_MODE = 'local_only'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

In a second terminal, from the repository root:

```powershell
Set-Location frontend
$env:NEXT_PUBLIC_API_BASE_URL = 'http://localhost:8000'
npm ci
npm run dev -- --hostname 127.0.0.1
```

Open <http://localhost:3000>. FastAPI docs are at <http://localhost:8000/docs>; `/health` is a liveness check. Keep both services local; there is no production authentication. For a production frontend build, set `NEXT_PUBLIC_API_BASE_URL` **before** `npm run build`.

For the synthetic demo, choose **Labeled test dataset**, enter `K12 B2B Sales`, and start discovery. The workspace also offers **Configured supplied file** (`SUPPLIED_FILE_PATH`), **Supplied URLs / JSON** (upload or paste records), and **Licensed provider API** (configured vendor). It opens the latest saved run when available. Select a source card to filter the roster or open a ranked row to inspect the score and excerpts. The Copilot accepts topics and filters such as `score >= 75` and `org: School Network`.

If the default ports are occupied, choose unused local ports: change Uvicorn's `--port`, add `--port PORT` to the Next.js command, point `NEXT_PUBLIC_API_BASE_URL` at the new API URL, and set `FRONTEND_ORIGIN` for the backend to the exact browser origin.

On macOS/Linux, run the backend commands from `backend/` using `python3 -m venv .venv`, `source .venv/bin/activate`, and `python` instead of the Windows executable path. Set `export ANALYSIS_MODE=local_only` for the backend and `export NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` for the frontend. For optional persistent settings, copy `.env.example` to a new repository-root `.env` only if one does not already exist. No credentials are needed for the synthetic demo.

With GNU Make, `make setup` installs both projects. Run `make run-api` and `make run-ui` in separate terminals. See [CONTRIBUTING.md](CONTRIBUTING.md) for test, coverage, demo, and audit commands.

## Environment variables

Backend `Settings` reads the **repository-root `.env`** when present; environment variables override it. Relative backend file paths are based on the repo root. Next.js reads its own environment (use the variable above or a frontend `.env.local` with only the public API URL). See [`.env.example`](.env.example) for the full list. Keep keys out of `NEXT_PUBLIC_*` and Git.

| Settings | Purpose |
| --- | --- |
| `ANALYSIS_MODE` | `auto` (default) uses configured chat and embeddings independently, with local fallbacks. `local_only` disables all model calls. Use `test` or `supplied` data mode for an offline run. |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Primary OpenAI-compatible chat. Set the URL, key, and model for an authorized service. |
| `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY`, `LLM_FALLBACK_MODEL` | Optional fallback chat service. Set all three or leave them blank. |
| `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL` | Authorized embedding service. |
| `LLM_BATCH_SIZE`, `LLM_MIN_INTERVAL_SECONDS`, `LLM_USE_RESPONSE_FORMAT`, `LLM_MAX_CALLS`, `EXPLAIN_WITH_LLM` | Chat batching and pacing, JSON response hint, optional per-run call cap, and optional model-assisted evidence selection. |
| `DATA_MODE`, `TEST_DATASET_PATH`, `SUPPLIED_FILE_PATH` | Default data mode and input paths. |
| `DATA_PROVIDER_BASE_URL`, `DATA_PROVIDER_API_KEY`, `DATA_PROVIDER_SEARCH_PATH`, `DATA_PROVIDER_COMMENTS_PATH`, `DATA_PROVIDER_MAX_PAGES`, `DATA_PROVIDER_FIELD_MAPPING` | Licensed vendor configuration. See the [adapter specification](docs/specs/linkedin-data-adapters.md) for fields, pagination, and reported totals. |
| `SQLITE_DB_PATH`, `POSTS_PER_RUN`, `RETENTION_DAYS`, `COMMENT_EXCERPT_MAX_CHARS` | Local database path, post limit (5), purge policy (30 days), and maximum stored excerpt length (280). |
| `FRONTEND_ORIGIN`, `NEXT_PUBLIC_API_BASE_URL` | Browser origin allowed by FastAPI (default `http://localhost:3000`) and API URL baked into the frontend (default `http://localhost:8000`). |

Service URLs require HTTPS, except on `localhost` and `127.0.0.1`. An unavailable model service in `auto` triggers a fallback and marks the affected ranking provisional.

## Supplied JSON and CSV

URLs entered in the workspace only select posts already present in the uploaded or pasted JSON. The app does not follow those URLs to fetch comments.

| Input | Required | Optional |
| --- | --- | --- |
| JSON file | Non-empty `phrase`, `posts` array, non-empty `comments` array. Inline and upload API requests may omit the inner `phrase`. | The outer API or CLI phrase controls discovery. |
| Each post | Unique HTTP(S) `url`, `author_name`, `snippet` (stored up to 300 characters). | `author_headline`, ISO 8601 `posted_at`, `provider_ref`, `comment_count_reported` or `expected_comment_count` (one non-negative integer; omit if unknown). |
| Each comment or reply | `post_url` matching a supplied post URL, `commenter_name`, `comment_text` (stored up to 280 characters). | `commenter_profile_url`, `commenter_provider_id`, `headline`, public `role`, `organization`, `location`, ISO 8601 `commented_at`. |

Fictional example for exercising the supplied format:

```json
{
  "phrase": "school leadership",
  "posts": [
    {
      "url": "https://example.invalid/posts/leadership-workshop",
      "author_name": "Synthetic Workshop Host",
      "posted_at": null,
      "snippet": "Notes from a school leadership workshop."
    }
  ],
  "comments": [
    {
      "post_url": "https://example.invalid/posts/leadership-workshop",
      "commenter_name": "Synthetic School Advisor",
      "headline": "I advise schools on enrollment",
      "comment_text": "We discussed enrollment planning across several schools.",
      "commented_at": null
    }
  ]
}
```

For CSV, point `--supplied-file` or `SUPPLIED_FILE_PATH` at a directory containing `posts.csv` and `comments.csv`. Use the record field names above as headers. The supplied adapter rejects inputs marked `LABELED_TEST_DATASET`; use `test` for the built-in fixture. See the [adapter specification](docs/specs/linkedin-data-adapters.md).

## API and CLI

| API | Purpose |
| --- | --- |
| `GET /health`, `GET /api/providers` | Health and provider configuration status. |
| `POST /api/runs`, `POST /api/discover` | Start `{phrase?, mode, posts_per_run?, supplied_data?, use_configured_supplied_file?}`; returns `202` and `{run_id}`. For supplied mode choose inline data or the configured file; otherwise the run waits for upload. |
| `POST /api/runs/{id}/supplied` | Upload JSON to a supplied run waiting in `awaiting_data`; not needed with inline `supplied_data`. |
| `GET /api/runs`, `GET /api/runs/{id}` | Run list, progress and warnings. |
| `GET /api/runs/{id}/posts`, `GET /api/runs/{id}/commenters?min_score=&persona=&limit=` | Post metadata/completeness and ranked people with post and comment links. |
| `GET /api/runs/{id}/export.csv`, `GET /api/runs/{id}/export.json`, `GET /api/runs/{id}/export?format=csv\|json` | Download a completed snapshot. |
| `DELETE /api/runs/{id}`, `POST /api/purge` | Delete an inactive run, or purge by optional `older_than_days` (defaults to configured retention). Does not delete downloaded files. |

From `backend/` with the virtual environment active (or substitute `.\.venv\Scripts\python.exe`):

```powershell
$env:ANALYSIS_MODE = 'local_only' # for offline test or supplied analysis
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

## Export glossary and traceability

| Fields | Meaning |
| --- | --- |
| `run_id`, `phrase`, `data_source`, `data_source_label`, `generated_at` | Run identity, search input, provenance code and label, and the saved completion time. Repeat downloads of the same snapshot are deterministic. |
| `link_id`, `post_id`, `commenter_id`, `comment_excerpt`, `commented_at` | A retained comment and its parents. Match `link_id` in CSV, JSON `posts[].commenters[].comments[]`, and JSON `commenters[].posts[].comments[]`. Count distinct `commenter_id` or `post_id` for people or posts. |
| `row_type`, `all_post_urls` (CSV) | A `comment_link` row repeats person and post fields for each comment; a `post` row preserves a post with no links, with blank commenter fields. `all_post_urls` contains a JSON array. CSV neutralizes spreadsheet formulas. |
| `phrase_match`, `comments_retrieved`, `comment_count_reported`, `expected_comment_count`, `comment_completeness` | Match level, retrieved count, two aliases for the source total, and comparison status. Missing totals or uncertain pagination mean completeness is unverified. |
| `rank`, `persona_label`, `persona_fit`, `multi_school_reach`, `engagement_depth`, `total_score`, `explanation` | Stored rank, persona, score components and reason. JSON groups the scores under `score_breakdown` (alias `scores`). |
| `profile_link_missing`, `weak_identity`, `role`, `organization`, `location` | Missing profile links do not prevent ranking. `weak_identity` flags the name-and-headline fallback when neither a profile URL nor provider ID identifies the commenter. Unsupported facts stay unknown. |
| `analysis_method`, `analysis_quality`, `provisional`, `needs_review` | Method and reliability. CSV repeats `run_analysis_method`, `run_analysis_methods` and JSON-encoded `run_warnings`; JSON keeps run metadata under `run`. |
| `evidence_level` | `supported`, `partial`, `insufficient_evidence`, or `clear_non_match`. Blank or null when unrecorded. |

## Discovery and ranking

The UI, API, and both ranked exports show `phrase_match`. From strongest to weakest: `exact` (literal phrase), `variant` (case, dash, or spacing differences), `tokens_all` (all meaningful search terms), `tokens_partial` (some), and `none`. Terms can appear in any order for token matches, including in compound hashtags. **Supplied mode** checks only the posts in your file or upload. It keeps eligible posts newest first up to the limit, including `tokens_partial` and `none`, and warns about both. Each label describes the snippet, independent of the commenter's score. API mode uses the same retention rule; test mode drops `none`.

Search phrases must contain 3–120 characters and at least two letters or digits after whitespace normalization. The personas, semantic anchors, and scores measure relevance to EDXSO’s K–12 outreach for any valid phrase. When a run has both matching and unmatched posts, commenters from all retained posts remain eligible for analysis. If no selected post matches, the CLI exits successfully and the API and workspace report: **No posts in this dataset match this phrase. Use Supplied URLs or Live API mode.** Run details include `no_match_message` and mark analysis and ranking `skipped`. Supplied and API posts remain visible with their match labels and ingestion counts. No ranked exports are generated for that run.

### How ranking works

The 0–100 score adds **persona fit (up to 50)**, **multi-school reach (up to 30)**, and **engagement depth (up to 20)**. Structured chat supplies the persona and grounded role evidence. Embeddings compare a commenter's text with K–12 and unrelated examples. Engagement rewards substantive excerpts on distinct posts; extra replies on one post do not add repeat points. The code calculates the score and cites the evidence in the explanation. See the [ranking spec](docs/specs/ranking.md).

The outreach gate is **≥75** (`min_score=75` in the API); full exports retain lower-ranked results. Dashboard bands are **high ≥80**, **moderate 50 to <80**, and **low <50**, with separate provisional indicators.

In `auto`, chat and embeddings can fail independently. Grounded rules recognize explicit school roles and first-person descriptions; local TF-IDF compares evidence with school and non-school examples. Each run uses one similarity method. Commenter methods are `llm+embedding`, `llm+local`, `rules+embedding`, or `rules+local`; genuinely different methods in one run appear as `mixed` with the exact list. Fallback scores are provisional (`analysis_quality=reduced`). `local_only` makes zero model requests. Historical methods that were never recorded stay unknown.

In `auto`, a commenter whose chat classification was unavailable can also have `needs_review`. With chat configured, `--resume` retries those rows while retaining the original similarity method, and reranks the same run ID without calling the model for evidence selection. Use a new export directory to keep earlier downloads intact.

### Alternate phrases

The built-in fixture has no matches for `school leadership` or `cricket coaching`. Save the fictional JSON above and pass its path as `--supplied-file`: `school leadership` gives one exact post match and one ranked commenter; `cricket coaching` retains the post and comment but skips ranking and ranked exports. The CLI and localhost `POST /api/runs` (with the JSON as `supplied_data`) gave the same results in a [fresh local clone](TECHNICAL_NOTE.md#fresh-clone-verification). Earlier private ingestion found three posts with some match for `school leadership` and none for `cricket coaching`.

## Real-data run

The author used their own LinkedIn account to manually collect public posts and comments. From the larger private collection, the author chose five posts using the rule **“recent posts about selling into K-12 schools”** before ranking this selection. The author checked the links and displayed totals by hand on **3 Dec 2026**. Collection used no scraping, automation, or bypass. The run is labeled `SUPPLIED`; EDXSO did not review or verify the sample.

| Post (selection order) | Retrieved | Reported | Gap |
| --- | ---: | ---: | ---: |
| #1 | 23 | 23 | 0 |
| #2 | 6 | 6 | 0 |
| #3 | 3 | 3 | 0 |
| #4 | 12 | 12 | 0 |
| #5 | 11 | 11 | 0 |
| **Total** | **55** | **55** | **0** |

LinkedIn may count replies differently, so matching totals do not prove every comment was captured. Post dates are approximate; all comment dates were dropped as unreliable. The author reported seeing truncated comment text and company-page comments without personal profile links. The run retained one commenter with no profile URL.

The final resumed run had **43 unique commenters**, all `llm+embedding`, with `analysis_quality=full` and **0 needing review**. Of 43, **35** had a role, **16** had an organization, and **0** had a location. Scores ranged from **0.00 to 64.11**, with **9.07** as the median. All 43 commenters engaged with exactly one selected post, so no one earned the repeat-engagement portion of the 20 engagement points. The top score also earned 26.11 of 50 persona-fit points and 30 of 30 reach points. No score reached the outreach gate.

The first pass encountered an HTTP 503 and unusable structured responses, leaving **5** commenters with provisional rule classifications. A first resume received an HTTP 503; the successful resume reclassified those five with one schema repair and reused the saved embeddings. The final CSV and JSON in the private `exports/llm-resumed/` directory reconcile with SQLite. See the [run history](TECHNICAL_NOTE.md#final-model-backed-supplied-run).

**Model processing:** Google Gemini received sanitized headlines and comment excerpts. Chat used `gemini-3.5-flash-lite` and also received short post snippets as context; embeddings used `gemini-embedding-001`. The requests omit name and profile URL fields. Free text can still identify people. Author’s provider terms review date: **[DATE REVIEWED]**.

No labeled real-data accuracy evaluation exists. `full` means both model stages produced usable results for every commenter; the quality of the real-data ranking remains unverified.

## Limitations and deliverables

**End-to-end test:** The offline `LABELED_TEST_DATASET` demo for `K12 B2B Sales` returned **5 posts, 76 comment records, and 50 unique commenters**, with provisional `rules+local` scores and zero model calls. An earlier model-backed run classified all 50 with no review flags. Both export formats were reconciled with SQLite. See the [test-run evidence](TECHNICAL_NOTE.md#appendix-test-run-evidence) for timings and ranking checks.

Coverage depends on the authorized input. Count comparisons flag discrepancies against reported totals; even matching counts cannot establish completeness. Scores estimate relevance, not verified roles or influence. Check `needs_review` results before using them. Regex redaction is not anonymization. Local SQLite and in-process background tasks are not a durable multi-user service; schedule purge externally for automatic retention enforcement.

**Privacy and retention:** Ingestion redacts email and phone patterns in post snippets, comment excerpts, names, and headlines before SQLite writes, including ingestion without analysis. This applies to newly ingested data; use `python -m cli audit` to check existing runs. Keep inputs under ignored `real-data/` and exports under an ignored `exports/` directory.

Use `python -m cli purge --run-id ID` to remove a run or `python -m cli purge` to apply `RETENTION_DAYS` (30 days by default). Purge excludes queued and running jobs. For eligible runs it deletes the posts, commenters, links, and model cache from SQLite. Delete raw and prepared files in `real-data/`, exports, browser downloads, and backups separately.

**Production access:** Confirm the lawful basis for collection and outreach, consent requirements, and permission for model processing and recording. Use authorized supplied exports or a licensed provider whose terms, coverage, and costs permit the use. The vendor adapter has been tested with mocks only. Add sign-in, access controls, a persistent job queue, and scheduled retention before shared use.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Workspace cannot reach the API | Check `GET /health`, the port, and `FRONTEND_ORIGIN`. Restart or rebuild Next.js if `NEXT_PUBLIC_API_BASE_URL` changed. |
| SQLite table or column missing | Run `python -m alembic upgrade head` from `backend/` against the same `SQLITE_DB_PATH`. |
| Provider unavailable or discovery failed | Check the stored warning, the supplied file shape, or the authorized provider’s configuration. |
| Reduced quality or review needed | Discovery can finish locally. With authorized chat configured in `auto`, use `--resume ID` to retry review rows. |
| Export returns `409` | Check that ranking finished and the run matched; if the response flags stored contact details, run the local audit. |

## Repository guide

```text
backend/app/                API, providers, pipeline, models and SQLite
backend/cli/                Typer entry points
backend/migrations/         Alembic schema history
backend/data/test_dataset/  Built-in labeled synthetic fixture
backend/tests/              Backend tests and mocked services
frontend/app/               Next.js workspace and Copilot
frontend/tests/             Frontend regression tests
docs/                       Architecture, schema, specs, traceability and demo
.github/workflows/          GitHub Actions checks
Makefile                    Setup, checks, services, demo and audit
```

| Looking for | Start here |
| --- | --- |
| Design and storage | [Architecture](docs/ARCHITECTURE.md), [SQLite schema](docs/schema.sql), [ranking spec](docs/specs/ranking.md) |
| Assignment evidence | [Technical note and run evidence](TECHNICAL_NOTE.md), [earlier assignment report](docs/ASSIGNMENT_REPORT.md), [acceptance and compliance matrix](docs/ASSIGNMENT_TRACEABILITY.md) |
| Demo and downloads | [Seven-minute walkthrough](docs/DEMO.md) · Labeled synthetic sample [CSV](docs/sample-output/LABELED_TEST_DATASET.csv) and [JSON](docs/sample-output/LABELED_TEST_DATASET.json). |
| Development and checks | [Contributing](CONTRIBUTING.md) and the [CI workflow](.github/workflows/ci.yml). Run `make test`, `make lint`, and `npm run build --prefix frontend` from the root. |
| License | [MIT](LICENSE) for the software and documentation. |
