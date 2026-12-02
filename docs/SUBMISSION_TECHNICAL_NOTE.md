# EDXSO AI Intern Assignment: LinkedIn School Influencer Discovery Tool

The [two-page technical note](../TECHNICAL_NOTE.md) is the submission note. Its [appendix](../TECHNICAL_NOTE.md#appendix-test-run-evidence) documents the synthetic runs, aggregate private results, and verification logs.

## 1. Overview

The tool helps EDXSO find people who may be relevant to its work with school networks and decision-makers. A user enters a phrase such as `K12 B2B Sales`. The tool labels up to five recent posts from the selected source, lists each commenter once, and ranks commenters by K–12 outreach fit when any selected post matches. The labeled test run returned **5 posts, 76 comments, and 50 unique commenters**. Those results can be downloaded as CSV or JSON.

## 2. Architecture

```text
1. Phrase input → 2. Post discovery → 3. Commenter extraction
                → 4. AI analysis → 5. Ranking → 6. Results and exports
```

A Next.js web app and a Typer command-line tool use the same Python workflow. The web app calls FastAPI, and SQLite stores the runs, posts, commenters, and links between them. The input stage checks the phrase. Discovery finds matching posts and records their URL, author, date, and snippet when available. Extraction combines duplicate commenters while keeping their links to each post. The AI stage analyses the text, the ranking stage calculates scores, and the results stage shows the evidence and offers exports. CSV uses one row per comment link; JSON groups the evidence by post and by commenter.

## 3. Data retrieval approach

LinkedIn has no public API for general phrase-based post search or comment retrieval. I used a clearly labeled fictional dataset (`LABELED_TEST_DATASET`) to test the whole workflow without needing LinkedIn access. The tool also accepts authorised CSV or JSON records and can be configured for a licensed provider. Post URLs alone are not enough: the matching comment records must also be available. The tool does not scrape LinkedIn or bypass login, CAPTCHA, rate limits, or access controls.

The author manually collected a private, hiring-heavy sample using their own LinkedIn account, without scraping or EDXSO verification. The dates are approximate. Preparation cleared nine pre-post comment timestamps and preserved the original file. Offline extraction verified five posts, 57 comments and replies, and 53 unique commenters. Reported totals were unavailable. Supplied mode retains eligible posts newest first, including partial or no matches. If none match, the run skips analysis, ranking, and ranked exports.

## 4. AI/ML method

The earlier model-backed synthetic run used Gemini `gemini-embedding-001` and Groq `openai/gpt-oss-120b`. Embeddings compare headline and excerpt evidence with school-sector and unrelated anchors. `auto` can fall back independently to rules for chat and TF-IDF for similarity. The verified offline run used `rules+local` and zero model calls.

The classification prompt tells the model to use only the text provided, treat post snippets as context, and leave role, organisation, or location blank when the text does not support them. The model returns structured JSON with a role category, school-sector indicators, confidence, multi-school reach, comment substance, and evidence quotes. Python checks the response format and verifies that quotes appear in the source. The app takes the displayed name and profile link from the source records.

## 5. Ranking logic

| Component | Maximum | How points are assigned |
| --- | ---: | --- |
| Role fit | 50 | Blend 60% role fit and 40% similarity. Local TF-IDF can contribute without a recognized role. |
| Multi-school reach | 30 | Award 0, 12, 22.5, or 30 points based on the evidence of reach. |
| Engagement | 20 | Blend 60% repeat substantive engagement across distinct posts and 40% excerpt substance. |

Python adds the points to give a score from 0 to 100. Outreach qualification uses ≥75. Dashboard bands are ≥80, 50 to <80, and <50. Ties use distinct post count, then name and a stable identity key. Fallback scores are provisional; unusable chat in `auto` also marks affected rows **Needs review**.

## 6. Data protection

The tool stores limited profile fields and supporting evidence. It redacts recognized contact patterns before truncation and caps excerpts at 280 characters. `purge` deletes eligible SQLite runs and their linked records, including model cache. Delete raw and prepared inputs, exports, downloads, and backups separately. Confirm permissions for real-data collection and analysis, and obtain consent when required.

## 7. Limitations

Synthetic checks verify the workflow, not LinkedIn coverage or ranking accuracy. The private sample was ranked with `local_only`; the scores are provisional, and the exports remain private. Missing totals or interrupted retrieval leave completeness unverified. Thin profile evidence can leave fields blank or make two people hard to distinguish. Review scores against their evidence.

## 8. Compliant path to production

For production, use authorized exports or a licensed LinkedIn data provider after evaluating terms, coverage, and costs. The vendor adapter has been tested only with mocks. Recording of the labeled test demo is pending.

An official API or authorised user-supplied exports are also options if they cover the required posts and comments. Before a real-data run, confirm permissions for outreach and model processing, check coverage against the source, and have EDXSO review a sample of ranked results. Before shared use, add sign-in, access controls, and scheduled deletion.

## 9. Setup and run instructions

Install Python 3.12+ and Node.js 20.9+. Follow the [README setup](../README.md#local-setup-windows-powershell) to install dependencies, migrate SQLite, and start FastAPI and Next.js in `local_only`. Open `http://localhost:3000`, select **Labeled test dataset**, enter `K12 B2B Sales`, and click **Run Discovery**. To run the same test from `backend/` with the virtual environment active and `ANALYSIS_MODE=local_only`:

```text
python -m cli run --phrase "K12 B2B Sales" --mode test --posts 5 --export-dir ./exports
```
