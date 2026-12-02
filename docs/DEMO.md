# EDXSO demo — 7-minute recording plan

Before recording, use a separate SQLite database containing only test runs. Set `SQLITE_DB_PATH` to a new path such as `backend/data/demo-test.sqlite3` in every backend terminal before following the [README](../README.md) to migrate SQLite and start the services. Open <http://localhost:3000/>. Use the clearly labeled `LABELED_TEST_DATASET` for the complete walkthrough. Keep a saved ranked test run in this database in case models are unavailable or the run takes longer than expected. Say when you switch to a saved run or cut a wait.

To use the verified local recording run, set `SQLITE_DB_PATH` to `backend/exports/demo/b9/demo.sqlite3` and open the saved run. Its CSV and JSON are in the same folder, both named `run-d9d44b1d-75b2-454a-bdac-a791e9507ac5` plus the extension. A new discovery run gets a different ID; if you record that run, export and submit its files instead.

Discuss the real sample using only the aggregate counts below. If private data appears in a take, remove that footage or blur all identifying details before sharing. Keep credentials, private files, and identifiers out of the recording.

| Time | Stage | Show and say |
| --- | --- | --- |
| 0:00–0:40 | Introduction | Show `DATA_SOURCE: LABELED_TEST_DATASET`. Explain that the app uses a test dataset, supplied records, or a configured licensed provider. It never scrapes LinkedIn. |
| 0:40–1:10 | 1. Phrase input | Type `K12 B2B Sales`, select **Labeled test dataset**, and click **Run Discovery**. The app accepts other phrases; scores always measure K–12 outreach fit. |
| 1:10–2:15 | 2. Post discovery | Follow the **Execution log** and show the five source cards. Point out the post links, dates, authors, snippets, and phrase-match tags. Explain that supplied mode labels all retained posts, even ones with no match, and does not fetch missing records. |
| 2:15–3:10 | 3. Commenter extraction | Compare extracted and reported counts and open the incomplete-post note. The verified test run had 76 comment records and 50 unique commenters. Open a synthetic profile from a post badge to show one person linked to multiple posts and a stored excerpt. |
| 3:10–4:10 | 4. Analysis | Open **View workflow graph**. Show the method for the run on screen. Chat and embeddings can classify and compare the evidence; `local_only` uses grounded rules and TF-IDF with zero model calls. Show a supported indicator, an unknown field, and the provisional notice for local results. |
| 4:10–5:25 | 5. Ranking | Show the score breakdown (50 role fit, 30 multi-school reach, 20 engagement), an evidence-level label, and a short explanation. In the verified offline run the synthetic advisor ranked #3 and the keyword vendor #35. Apply and clear a filter. |
| 5:25–6:30 | 6. Results | Download CSV and JSON. Show the run ID, phrase, source label, post link, and commenter link fields. CSV uses one row per comment link; JSON groups the same records by post and by commenter. |
| 6:30–7:00 | Limits and privacy | Private ingestion found five posts, 57 comments and replies, and 53 unique commenters. Reported totals were unavailable, dates were approximate, and EDXSO did not verify the hiring-heavy sample. Explain what that means for coverage and ranking. Mention retention and the licensed provider option. |

From `backend/` in Windows PowerShell, use either the UI run above or the CLI to produce a new run; the audit uses no model calls:

```powershell
$env:ANALYSIS_MODE = 'local_only'
.\.venv\Scripts\python.exe -m cli run --phrase "K12 B2B Sales" --mode test --top 50 --export-dir ./exports
.\.venv\Scripts\python.exe -m cli list-runs
.\.venv\Scripts\python.exe -m cli audit
```

If a provider is unavailable, use the saved labeled run or its export. A no-match run completes cleanly with a message and no rankings. If sources or models fail, show the corresponding message and distinguish that run from the completed demo result.

Before submitting, check that the recorded video runs 5–10 minutes. Include the CSV and JSON from the labeled test run shown in the video, along with the repository and video links. Share the files through the submission channel and keep the export directory outside Git.
