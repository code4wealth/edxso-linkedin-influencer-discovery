# EDXSO demo — 7-minute recording plan

Before recording, set `SQLITE_DB_PATH` to a new test-only path such as `backend/data/demo-test.sqlite3` in every backend terminal. Follow the [README quick start](../README.md#local-setup-windows-powershell) to migrate SQLite and start FastAPI and Next.js with `ANALYSIS_MODE=local_only`. Open <http://localhost:3000/>. Run the built-in fixture once so a saved `LABELED_TEST_DATASET` run is available if you need to cut a wait. Say when you switch to a saved run. Use its exports if that is the run shown in the video.

Show only labeled test data on screen. Keep credentials and private files out of view. Describe the real-data run using the aggregate counts below; no real profiles or excerpts appear in the recording.

| Time | Stage | Show and say |
| --- | --- | --- |
| 0:00–0:40 | Introduction | Show `DATA_SOURCE: LABELED_TEST_DATASET`. Explain that the app uses a test dataset, supplied records, or a configured licensed provider. It never scrapes LinkedIn. |
| 0:40–1:10 | 1. Phrase input | Type `K12 B2B Sales`, select **Labeled test dataset**, and click **Run Discovery**. The app accepts other phrases; scores always measure K–12 outreach fit. |
| 1:10–2:15 | 2. Post discovery | Follow the **Execution log** and show the five source cards. Point out the post links, dates, authors, snippets, and phrase-match tags. Explain that supplied mode labels all retained posts, even ones with no match, and does not fetch missing records. |
| 2:15–3:10 | 3. Commenter extraction | Compare retrieved and reported counts. The labeled fixture returns 76 comment records and 50 unique commenters. Open a synthetic row linked to several posts. Explain that one resolved identity gets one ranked row and keeps all its comment links. |
| 3:10–4:10 | 4. Analysis | Open **View workflow graph** and point out the method on screen. Explain that chat classifies grounded persona evidence and embeddings compare semantic similarity. The offline recording uses provisional `rules+local` scores (grounded rules and TF-IDF, zero model calls). Point out an unknown field. |
| 4:10–5:25 | 5. Ranking | Open a synthetic result and point to the three component caps: 50 persona fit, 30 multi-school reach, 20 engagement. Read its short explanation and show the source excerpt supporting it. Apply and clear a persona or score filter. |
| 5:25–6:30 | 6. Results | Download CSV and JSON. Show the run ID, phrase, source label, post link, and commenter link fields. CSV uses one row per comment link; JSON groups the same records by post and by commenter. |
| 6:30–7:00 | Limits and privacy | Say: “The private run had 5 posts, 55 comment links, and 43 unique commenters. After resume, all 43 used chat and embeddings, the run reported full analysis coverage, and 0 needed review. The five retrieved counts matched the displayed totals. Reply counting can differ, so matching totals do not prove completeness. Post dates are approximate and comment dates were dropped. EDXSO did not review the ranking, and there is no labeled real-data accuracy evaluation.” |

From `backend/` in Windows PowerShell, use either the UI run above or the CLI to produce a new run; the audit uses no model calls:

```powershell
$env:ANALYSIS_MODE = 'local_only'
.\.venv\Scripts\python.exe -m cli run --phrase "K12 B2B Sales" --mode test --top 50 --export-dir ./exports
.\.venv\Scripts\python.exe -m cli list-runs
.\.venv\Scripts\python.exe -m cli audit
```

See the labeled [sample CSV](sample-output/LABELED_TEST_DATASET.csv) and [sample JSON](sample-output/LABELED_TEST_DATASET.json) for the export layout. A no-match run completes with a message and no rankings. If sources or models fail, show the corresponding message and distinguish that run from the completed demo result.

Before submitting, check that the recorded video runs 5–10 minutes. Include the matching CSV and JSON from the labeled test run shown in the video, along with the repository and video links. Keep private inputs and private exports out of the submission and Git.
