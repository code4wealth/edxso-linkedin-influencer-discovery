# EDXSO demo — 7 minutes

Before recording, migrate SQLite and start both local services using the [README](../README.md). Confirm the model endpoints are available. If chat cannot classify the run, show the review warning and do not present fallback ranks as a successful hybrid-ranking validation.

**Mode used in the smoke run: `test` / `LABELED_TEST_DATASET`. Real, lawfully obtained supplied data is preferred; the synthetic test dataset is a labeled fallback.** If switching to real data, say `SUPPLIED` or `API` out loud in the introduction and use only data authorized for the demo and model processing.

| Time | Show and say |
| --- | --- |
| 0:00–0:45 | Open the dashboard. Point to the source banner, state the selected data mode, and explain why the tool does not scrape or use LinkedIn login automation. |
| 0:45–2:30 | Enter `K12 B2B Sales` and start a run. Show the six stage indicators, warnings, and five post rows. Point out phrase match and compare reported versus retrieved comments. In the synthetic fixture one post retrieves 16 of 18. |
| 2:30–4:00 | Show the ranked table and the 50/30/20 score components. Filter by persona and minimum score, then clear filters. Explain review flags and why a score is not a verified role or endorsement. |
| 4:00–5:00 | Expand a commenter row and follow its post-to-comment mappings visually. For the three-post fixture person, show the same unique person linked to three posts. Show one grounded explanation and its supporting excerpt; do not expose private data. |
| 5:00–6:15 | Download CSV and JSON. Show source label, run ID, phrase and timestamp in both; explain that CSV repeats per comment link and JSON groups those same links under posts and commenters. |
| 6:15–7:00 | Run `python -m cli audit` from `backend/` and show the seven checks. Explain retention, cascaded deletion, and that downloaded copies must be handled separately. |

For a CLI walkthrough of the same workflow, run `python -m cli run --phrase "K12 B2B Sales" --mode test --export-dir ./exports` from `backend/`. Use the saved exports if the model is unavailable; explicitly disclose the run mode and whether it used review fallback.
