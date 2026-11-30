# EDXSO demo — 7-minute recording plan

Before recording, migrate SQLite and start both local services using the [README](../README.md). Open <http://localhost:3000/>. These are editing cues, not measured screen or pipeline timings. If chat cannot classify the run, show the review warning and do not present provisional ranks as successful hybrid ranking.

**Mode used in the smoke run: `test` / `LABELED_TEST_DATASET`. Real, lawfully obtained supplied data is preferred; the synthetic test dataset is a labeled fallback.** If switching to real data, say `SUPPLIED` or `API` out loud in the introduction and use only data authorized for the demo and model processing.

| Time | Show and say |
| --- | --- |
| 0:00–0:45 | At **Start a discovery run**, point out the source banner. Explain **Synthetic test dataset**, **User-supplied JSON**, and **Licensed provider API**. No scraping, sign-in automation, or direct LinkedIn API calls. |
| 0:45–2:30 | Enter `K12 B2B Sales` in **Search phrase**, select **Synthetic test dataset**, and click **Run discovery**. Show **Run progress** (Phrase input → Post discovery → Commenter extraction → AI analysis → Ranking → Results & export), then **Discovered posts**. Compare **Comments retrieved** with **Reported** and show the incomplete-post warning. |
| 2:30–4:00 | In **Ranked commenters**, use **Persona filter** and **Minimum score**, then clear the filters. Show **Persona & evidence**, **Score breakdown** (50/30/20), and **Total**. Compare the semantic advisor with the keyword-stuffed vendor. Explain that scores estimate relevance, and show **Weak identity** or **Needs review** when present. |
| 4:00–5:00 | Find Test Persona 001 and click **Show 3** in **Posts**. Scroll through the linked posts and excerpts for that one deduplicated commenter. Show a headline citation and an `other` explanation. |
| 5:00–6:15 | Click **Export CSV** and **Export JSON** above the table. Show source, run ID, and timestamps. CSV has one line per comment link; JSON nests the same evidence under both posts and commenters. |
| 6:15–7:00 | Run the CLI audit below. Explain retention, cascaded deletion, deletion of downloaded copies, and the need for lawful access and authorization for model processing and any recording. |

From `backend/` in Windows PowerShell, use either the UI run above or the CLI to produce a new run; the audit uses no model calls:

```powershell
$env:LLM_MAX_CALLS = '30'
.\.venv\Scripts\python.exe -m cli run --phrase "K12 B2B Sales" --mode test --top 50 --export-dir ./exports
.\.venv\Scripts\python.exe -m cli list-runs
.\.venv\Scripts\python.exe -m cli audit
```

If a provider is unavailable, use a saved labeled export and say it is a prior run. For authorized real data, select **User-supplied JSON** and upload the file, or use `--mode supplied --supplied-file ../real-data/YOUR_FILE.json`; do not show data for which recording permission is absent.
