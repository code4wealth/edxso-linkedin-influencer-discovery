# Technical Note — EDXSO LinkedIn School Influencer Discovery

## 1. System Architecture

The Next.js dashboard starts runs through FastAPI. The Typer CLI calls the same Python pipeline directly. Both can read a saved run without repeating discovery or model calls. The pipeline takes a phrase, selects posts, ingests comments, analyzes the commenters, ranks them, and prepares exports. The [README diagrams](README.md#architecture) show how these parts fit together.

[SQLite](docs/schema.sql) stores the posts, commenters, and a link for each retained comment. The app deduplicates by normalized profile URL, then provider ID, then name and headline. The last case is flagged as a weak identity. A commenter can appear once in the ranking and still link to many posts. CSV has one row per comment link and preserves posts without links; JSON groups the same links under both posts and commenters.

## 2. Data Retrieval and LinkedIn API Limitations

LinkedIn does not offer a public API for general phrase-based post search and comment extraction. The app never fetches LinkedIn pages or signs in. It accepts customer-supplied JSON or CSV (`SUPPLIED`), records from a configured licensed provider (`API`), or the fictional fixture (`LABELED_TEST_DATASET`). The final private sample was collected manually and entered through supplied mode. The public demo uses the labeled test fixture.

From strongest to weakest, `phrase_match` is `exact` (literal), `variant` (normalized case, dashes, or whitespace), `tokens_all`, `tokens_partial`, or `none`. Test mode excludes `none`. Supplied and API modes keep the newest eligible posts up to the limit and warn on weak matches. If every retained post is `none`, those modes keep the records and skip analysis, ranking, and ranked exports.

For production, choose a licensed provider or customer-supplied exports after reviewing terms, permitted access and processing, coverage, and total cost. The vendor adapter has been exercised with mocks; live coverage and cost have not been established.

## 3. AI/ML Ranking Method

The score estimates K–12 outreach fit for any search phrase. Chat classifies personas using JSON checked against a schema. The app checks quotations against the input and leaves unsupported profile facts unknown. Embeddings compare the text with school-sector and unrelated examples; the gap between their best matches gives the similarity input. The final supplied run used `llm+embedding` for every commenter (`analysis_quality=full`, no review rows).

| Component | Maximum | How points are assigned |
| --- | ---: | --- |
| Persona fit | 50 | With embeddings, multiply the 60% role-fit / 40% similarity blend by role confidence. With local TF-IDF, only the role term is confidence-weighted. |
| Multi-school reach | 30 | Award 0, 12, 22.5, or 30 points based on evidence of reach. |
| Engagement depth | 20 | Blend 60% repeat engagement across distinct posts and 40% excerpt substance. A repeat counts only when its post has a substantive excerpt. |

Python adds the points and rounds the total to two decimals. The explanation cites a source excerpt and describes engagement. The outreach gate is ≥75; the dashboard bands are ≥80, 50 to <80, and <50. In `auto`, unavailable chat falls back to rules and flags affected rows for review; unavailable embeddings trigger local TF-IDF for the run. Fallback scores are provisional. `local_only` makes no model requests.

<div style="break-after: page;"></div>

## 4. Privacy and Data Protection

For posts, the app keeps source URLs, public author fields, dates, and snippets. For commenters it keeps a display name, available profile URL or provider ID, headline, public role, organization and location when supported, and comment excerpts of up to 280 characters. It also stores run links, analysis, scores, and validated model cache entries. Ingestion removes recognized email and phone patterns before truncation. Redaction does not anonymize the text.

Google Gemini processed the final supplied run: `gemini-3.5-flash-lite` for chat and `gemini-embedding-001` for embeddings. Both received sanitized headlines and comment excerpts; chat also received short post snippets. Model requests omit name and profile URL fields. Free text can still identify people. Author’s provider terms review date: **[DATE REVIEWED]**.

The default retention window is 30 days. A scheduled purge can enforce it; a CLI or API action can also delete an inactive run. Purge removes the run’s SQLite records and model cache. Raw and prepared inputs, exports, browser downloads, and backups must be removed separately. Keep those files and credentials out of Git.

## 5. Limitations

Agreement with displayed counts does not prove completeness: LinkedIn may count replies differently, and some displayed text was truncated. Post dates are approximate. Comment dates were dropped as unreliable. Missing public facts limit the evidence available to the models.

EDXSO did not verify the supplied sample or review the ranking. There is no labeled accuracy evaluation for the real data. `full` describes model coverage, not accuracy or suitability for outreach. The MVP runs locally; shared use would require authentication, access controls, durable jobs, and scheduled retention.

## 6. Local Setup

Install Python 3.12+ and Node.js 20.9+. Follow the [README quick start](README.md#local-setup-windows-powershell) to migrate SQLite and start FastAPI and Next.js with `ANALYSIS_MODE=local_only`. At `http://localhost:3000`, choose **Labeled test dataset** and enter `K12 B2B Sales`. From `backend/` with the virtual environment active, `python -m cli run --mode test --phrase "K12 B2B Sales" --export-dir ./exports` generates the same labeled snapshot format. No model credentials are needed. For supplied model analysis, configure authorized model services locally and keep private inputs and outputs separate from the [demo](docs/DEMO.md).

<div style="break-after: page;"></div>

## Appendix: Test Run Evidence

### Final model-backed supplied run

The author manually selected five public posts from a larger private collection before ranking the selection and checked the links and totals on 3 Dec 2026. In selection order, retrieved/reported were **23/23, 6/6, 3/3, 12/12, and 11/11**. Preparation retained five approximate post dates and dropped 55 comment dates. The run stored **5 posts, 43 unique commenters, and 55 comment links**. The post match counts were one `tokens_all`, three `tokens_partial`, and one `none`.

| Snapshot or check | Model calls | Outcome |
| --- | ---: | --- |
| Synthetic chat check before the supplied run | 1 chat | HTTP 200 and valid structured reply. |
| New supplied run | 12 chat, 2 embedding | `mixed`, `reduced`: 38 `llm+embedding` and 5 `rules+embedding`. One HTTP 503 and three unusable structured replies; no HTTP 429 or timeout. |
| First resume | 1 chat | HTTP 503; all five review rows remained. No further request in this attempt. |
| Successful resume | 2 chat | The batch passed after one schema repair. No HTTP 429, 503, timeout, or embedding call. `llm+embedding`, `full`, 0 needing review. |

The final scores were **0.00 / 9.07 / 64.11** minimum, median, and maximum. No score reached 75. All 43 commenters engaged with just one selected post, so none earned repeat-engagement points. Role, organization, and location were populated for **35 / 16 / 0**. One persona changed and three people moved more than five places compared with the first ranking. The final private CSV and JSON in `exports/llm-resumed/` reconcile with SQLite by post, commenter, score, and comment link. The original supplied snapshot and first resume were kept separately.

### Earlier model-backed synthetic run — `LABELED_TEST_DATASET`

- Run `7a9a39e2-d83b-421c-b203-8008a76efaa6`: 5 posts, 76 comment records, 50 unique commenters classified, 0 needing review, and 1 missing profile URL. Both CSV and JSON matched SQLite. Both synthetic acceptance gates passed.
- Wall time: 108.36 seconds; 18 of 60 allowed model calls (2 Gemini `gemini-embedding-001` calls, 10 successful Groq `openai/gpt-oss-120b` chat calls, and 6 recovered HTTP 429s).
- Role, organisation, and location populated: 32/0/0. The fixture's headlines contain no named organisations or locations; a mocked-headline test checks that both fields are stored when supported.
- Personas: 40 `other`, 4 `consultant_advisor`, and one each `decision_maker_connector`, `edtech_entrepreneur`, `former_principal`, `network_operator`, `school_director_owner`, and `trustee`. The semantic advisor ranked #6, the keyword-stuffed vendor #50, the furniture technician #35, and the other synthetic identity with the same name #10.

### Earlier synthetic runs and calibration

| `LABELED_TEST_DATASET` run | Classified / review | Role / organisation / location | Advisor / vendor / technician ranks |
| --- | --- | --- | --- |
| Before evidence rule (102.49 s, 19 calls, 7 recovered rate limits) | 50 / 0 | 47 / 0 / 0 | #8 / #42 / #43 |
| Windows clone rerun `e773670a-c5dc-4d1b-b6ef-b23625749d35` (112.10 s, 18/30 calls, 7 rate limits, 1 timeout) | 40 / 10 | 19 / 0 / 0 | #4 / #43 / #37 |
| Resume of the same run (2 chat calls) | 50 / 0 | 24 / 0 / 0 | #4 / #49 / #38 |

All 50 commenter input hashes matched across these snapshots. In the partial run, the 10 review rows had previously had roles; another 18 roles went blank across the 40 classified rows. The resume filled five of the 10 and preserved the other 40 classifications. Four of five examined classifications moved to `other` when the source quote did not establish the claimed role or multi-school reach. One advisor label still rested on a partnerships headline, a reminder that a verbatim quote can be real without supporting the conclusion. The retained cache contains validated results, so it cannot tell whether a missing role came from model omission or validation. The resumed exports also reconciled with SQLite.

The embedding contrast is the best cosine score across eight persona anchors and one school-ecosystem anchor minus the best score across six generic anchors. The app normalizes the margin with `clamp((margin − 0.05) / 0.50, 0, 1)`. On [20 separate synthetic calibration profiles](backend/data/calibration/profiles.json), cutoffs 0, 0.05, and 0.10 got 15/20, 18/20, and 13/20 correct. Positive margins were 0.013 to 0.111 and negative margins −0.078 to 0.047, so they overlapped. This is calibration for these fixtures and this embedding model.

In the held-out 50-person fixture, min/median/max were `0.52887/0.60373/0.82201` for school persona similarity, `0.56483/0.62152/0.73188` for non-school similarity, and `−0.15814/−0.00396/0.15050` for the margin. The cutoff got 13 of 14 labeled relevance cases right; the other 36 contribute only to the distributions. The advisor, vendor, and technician margins were `0.09935`, `0.00035`, and `−0.01228`. These checks do not estimate real-world ranking quality.

### Earlier five-post baseline — `SUPPLIED`

The posts below are numbered newest first by their approximate supplied dates. A dash means the source did not report a total.

| Post | `phrase_match` | Retrieved comments/replies | Reported comments |
| --- | --- | ---: | ---: |
| P1 | `tokens_all` | 11 | — |
| P2 | `tokens_all` | 4 | — |
| P3 | `tokens_all` | 23 | — |
| P4 | `tokens_partial` | 12 | — |
| P5 | `tokens_all` | 7 | — |

All five reported totals were unknown. Preparation removed three emails, zero phone numbers, and nine inconsistent pre-post timestamps without changing the raw file. After synthetic validation of the revised ranking, one `local_only` rerun ranked 53 commenters with 57 traceable links and zero model requests. The private CSV and JSON reconciled with SQLite. The minimum, median, and maximum provisional scores were 0.00, 2.15, and 35.71. See the [baseline and revised aggregates](docs/ASSIGNMENT_REPORT.md#what-the-real-sample-showed).

Earlier alternate-phrase checks found one `tokens_all`, two `tokens_partial`, and two `none` for `school leadership` in the private input; `cricket coaching` had five `none`. Both phrases had zero matches in the test fixture. The three no-match runs completed without model calls or ranked exports.

A later baseline pass recorded hand-checked totals matching all 57 rows and produced `rules+embedding`: 53 embedding scores, 53 review rows, three embedding calls and a chat HTTP 401. The baseline input, database and exports were backed up under the ignored `real-data/` directory before preparing the final selection.

### Local verification

Offline verification output (temporary SQLite and synthetic fixtures):

```text
pytest: 199 passed; no skips or warnings
Ruff: lint and format checks passed
frontend: 2 tests passed; lint and production build passed
browser: source labels, fallback, missing profile link, unknown totals, CSV/JSON passed
SQLite: documented DDL matched all 11 objects at 0007_comment_retrieval
CLI: LABELED_TEST_DATASET | 5 posts | 76 links | 50 commenters | 0 model calls | 0.16 s
Analysis method: rules+local | reduced quality, provisional scores
CLI audit: 10/10 checks passed
```

In the current offline synthetic CLI check, the semantic advisor ranked #3 (39.48) and the keyword vendor #35 (6.13). A separate labeled fixture tested four target personas against a job-seeker and a keyword-repeating vendor, and verified that substantive engagement earns points without a persona match. The export integrity tests reconciled generated CSV and JSON with SQLite for both mocked `llm+embedding` and `local_only`.

### Fresh-clone verification

A fresh local clone received the current uncommitted source and docs, excluding ignored files. Python 3.12 and Node 24 were used. Frontend `npm ci` used the offline npm cache. The documented `pip` install could not resolve build dependencies offline; cached `uv` packages installed the app, pytest and Ruff in a fresh environment. The offline cache lacked `coverage`, so no branch-coverage result was generated. Alembic, FastAPI, Next.js in development and production build modes, the browser smoke check, and the suite above passed. The schema check matched all 11 documented objects against Alembic head.

| Phrase | Mode | Posts / comment links / ranked | Result in CLI and localhost API |
| --- | --- | --- | --- |
| `school leadership` | Test | 0 / 0 / 0 | No match; no ranked exports |
| `cricket coaching` | Test | 0 / 0 / 0 | No match; no ranked exports |
| `school leadership` | Supplied fictional README JSON | 1 / 1 / 1 | Exact match; CSV and JSON reconciled |
| `cricket coaching` | Supplied fictional README JSON | 1 / 1 / 0 | Post and comment retained; analysis and ranking skipped |

The saved labeled demo (`d9d44b1d-75b2-454a-bdac-a791e9507ac5`) has 5 posts, 76 comment links, and 50 ranked commenters. Its CLI CSV and JSON match the localhost API downloads byte for byte. The local `backend/exports/demo/b9/` folder contains the verified pair and a synthetic-only database for recording. The video and submission remain pending.
