# EDXSO demo — 7-minute recording plan

Before recording, migrate SQLite and start both local services using the [README](../README.md). Open <http://localhost:3000/>. These are editing cues, not measured screen or pipeline timings. If chat cannot classify the run, show the review warning and do not present provisional ranks as successful hybrid ranking.

**Mode used in the smoke run: `test` / `LABELED_TEST_DATASET`. Real, lawfully obtained supplied data is preferred; the synthetic test dataset is a labeled fallback.** If switching to real data, name the chosen source in the introduction and use only data authorized for the demo and model processing.

| Time | Show and say |
| --- | --- |
| 0:00–0:45 | Show the `DATA_SOURCE` pill in the top bar. Explain **Labeled Test Dataset**, **Real Curated CSV**, **Supplied URLs / JSON**, and **Compliant API**. The app gets posts and comments through its source adapters. |
| 0:45–2:30 | Enter `K12 B2B Sales` in **Phrase input**, select **Labeled Test Dataset**, and click **Run Discovery**. Follow the Copilot’s **Execution log**, then show **Discovered LinkedIn posts**. Compare extracted and reported comment counts and open any incomplete-post note. |
| 2:30–4:00 | Use an engagement bar or a persona node to filter **Ranked school influencers**, then clear the filters. Compare the semantic advisor with the keyword-stuffed vendor. Open a profile and show the score breakdown (50/30/20) and rationale. Explain why a result marked **Needs review** is provisional. |
| 4:00–5:00 | Find Test Persona 001 and click one of the post badges in the roster. The profile drawer opens at that source. Show the linked posts and chronological stored excerpts for that one commenter. |
| 5:00–6:15 | Click **Download CSV** and **Download JSON** above the roster. Show source, run ID, and timestamps. CSV has one line per comment link; JSON nests the same evidence under both posts and commenters. |
| 6:15–7:00 | Run the CLI audit below. Explain retention, cascaded deletion, deletion of downloaded copies, and the need for lawful access and authorization for model processing and any recording. |

From `backend/` in Windows PowerShell, use either the UI run above or the CLI to produce a new run; the audit uses no model calls:

```powershell
$env:LLM_MAX_CALLS = '30'
.\.venv\Scripts\python.exe -m cli run --phrase "K12 B2B Sales" --mode test --top 50 --export-dir ./exports
.\.venv\Scripts\python.exe -m cli list-runs
.\.venv\Scripts\python.exe -m cli audit
```

If a provider is unavailable, open a saved labeled run or export and say it is a prior run. For authorized real data, select **Supplied URLs / JSON** and upload the file, or use `--mode supplied --supplied-file ../real-data/YOUR_FILE.json`; do not show data for which recording permission is absent.
