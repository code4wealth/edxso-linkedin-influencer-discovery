# Technical Note — EDXSO LinkedIn School Influencer Discovery

## 1. System Architecture

Next.js and the Typer CLI share a [six-stage pipeline](docs/ARCHITECTURE.md) through FastAPI and direct Python calls, respectively. [SQLite](docs/schema.sql) links runs, posts, commenters and excerpts. Dedupe uses profile URL, provider ID, or name and headline (weak identity). CSV has one row per comment link plus post-only rows; JSON groups the links by post and commenter.

## 2. Data Retrieval and LinkedIn API Limitations

LinkedIn lacks a public general-purpose search and comments API. The app uses supplied records, licensed providers, or `LABELED_TEST_DATASET`; it does not scrape or sign in. Match levels are `exact`, `variant`, `tokens_all`, `tokens_partial`, and `none`. Test mode excludes `none`. With no match, the run skips analysis, ranking and ranked exports.

The author collected a hiring-heavy sample using their own LinkedIn account. Dates are approximate; EDXSO did not verify it. Offline ingestion found five posts, 57 comments and replies, and 53 unique commenters with supplied links. The source did not report per-post totals.

## 3. AI/ML Ranking Method

The score estimates K–12 outreach fit for any phrase. Embeddings compare text with school-sector and unrelated anchors. Chat classifies personas using validated JSON. Explanations cite source evidence and engagement; unsupported facts stay unknown.

| Component | Maximum | How points are assigned |
| --- | ---: | --- |
| Persona fit | 50 | Blend 60% role fit and 40% similarity; local TF-IDF can score without a role match. |
| Multi-school reach | 30 | Award 0, 12, 22.5, or 30 points based on evidence of reach. |
| Engagement depth | 20 | Blend 60% repeat substantive engagement and 40% excerpt substance. |

Scores use a ≥75 outreach gate; the workspace displays ≥80, 50 to <80, and <50 bands. In `auto`, unavailable chat falls back to grounded role rules and marks affected rows for review; unavailable embeddings trigger TF-IDF for the entire run. Fallback scores are provisional. `local_only` makes zero model calls. `--resume` retries review rows while retaining the run’s similarity method.

<div style="break-after: page;"></div>

## 4. Privacy and Data Protection

Ingestion redacts recognized email and phone patterns before truncation; excerpts are capped at 280 characters. Model payloads omit name and profile URL fields, though headlines, excerpts, and chat's post snippets can still identify people. Service endpoints use HTTPS except for loopback development. Purge cascades through SQLite, including model cache, but excludes queued and running runs. Schedule purge to enforce the default 30-day retention. Delete inputs, exports, downloads, and backups separately.

## 5. Limitations

Reported counts measure agreement with a source; approximate dates do not establish freshness. The private run used provisional local rankings and kept both exports private. The vendor adapter has been tested with mocks. Production requires authorized access and processing, a terms and coverage review, human validation of rankings, and authentication, access controls, a durable queue and scheduled retention for shared use.

## 6. Local Setup

Install Python 3.12+ and Node.js 20.9+. Follow the [README setup](README.md#local-setup-windows-powershell) to migrate SQLite and start FastAPI and Next.js in `local_only`. In the workspace at `http://localhost:3000`, choose **Labeled test dataset** and enter `K12 B2B Sales`. From `backend/`, the equivalent is `python -m cli run --phrase "K12 B2B Sales" --mode test --export-dir ./exports`. See the [seven-minute demo plan](docs/DEMO.md).

<div style="break-after: page;"></div>

## Appendix: Test Run Evidence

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

### Offline supplied run — `SUPPLIED`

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
