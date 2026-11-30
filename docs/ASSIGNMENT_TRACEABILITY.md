# Assignment traceability

Verified locally: 109 offline pytest tests passed, as did Ruff lint/format, npm lint/build, and CLI audit (10/10). The earlier browser smoke used mocked models; see the [technical note](../TECHNICAL_NOTE.md) for live synthetic measurements and remaining gaps.

## Deliverables

| Requirement | Evidence |
| --- | --- |
| Local MVP and source repository | [Windows setup, API and CLI](../README.md); [`frontend/app`](../frontend/app), [`backend/app`](../backend/app), [`backend/migrations`](../backend/migrations); dependency manifests and `.env.example`. No public deployment. |
| Lawful access, distinct data modes and no fabricated real profiles | [`providers`](../backend/app/providers), [fixture description](../backend/data/test_dataset/README.md) and source banner in [`page.tsx`](../frontend/app/page.tsx). No real sample or vendor license supplied. |
| Explainable hybrid ranking and target personas | [Technical note](../TECHNICAL_NOTE.md), [ranking spec](specs/ranking.md), `test_analysis.py` and `test_ranking.py`. |
| Traceable CSV and JSON | [`export.py`](../backend/app/pipeline/export.py), `test_export.py`, and `python -m cli export --run-id ID --format both --out ./exports`. Live synthetic exports generated locally; not committed. |
| 5–10 minute demo and short technical note | [Demo script](DEMO.md) (7 minutes planned), [technical note](../TECHNICAL_NOTE.md). |

## PRD §10 acceptance — `K12 B2B Sales`

| # | Result | Evidence |
| --- | --- | --- |
| 1 | PASS | The bounded live CLI completed and printed the labeled run summary; `test_cli_runs_and_audits_then_purges` covers the offline path. |
| 2 | PASS | Live run stored 5 labeled posts; `test_discovery_returns_five_recent_labeled_posts`. |
| 3 | PASS | `test_exports_preserve_snapshot_and_traceability` checks the three-post commenter in DB, CSV and JSON. |
| 4 | PASS | Live DB audit clean; same integrity test reconciles link counts and IDs. |
| 5 | PASS initial synthetic; BLOCKED on rerun | The initial live run classified 50/50; the latest rerun classified 40/50 after provider limits and a timeout. A mocked supplied profile verifies named organisation and city. |
| 6 | PASS synthetic | `test_formula_and_calibration`, `test_ranking_uses_distinct_posts_then_name_and_reproduces_stored_totals`, and export reconciliation. The live Stage A advisor outranked the unrelated vendor. |
| 7 | PASS synthetic | `test_semantic_only_advisor_outranks_keyword_stuffing`; see the [technical note](../TECHNICAL_NOTE.md) for measured live ranks. |
| 8 | PASS | `test_explanations_filter_unsupported_evidence_and_facts`; no invented citation when source evidence is absent. |
| 9 | PASS | Local browser smoke with mocked models checked the source banner, six stages, five posts, 50 ranked rows, expandable excerpts/HTTPS links, and both export attachment URLs. `test_exports_preserve_snapshot_and_traceability` verifies both downloads against DB and CLI bytes. |
| 10 | PASS | CLI audit 10/10 and review of runtime network paths. |
| 11 | PASS | `test_csv_round_trip_keeps_multiple_comments_and_safe_quoting` runs CLI with supplied JSON; `test_api_explicit_paths_and_waiting_upload` checks inline/later upload and unconfigured API rejection. |
| 12 | PASS | `test_discovery_returns_five_recent_labeled_posts` and `test_supplied_limits_to_recent_matching_posts`; UI displays `exact\|variant\|none` per override. |
| 13 | PASS | `test_pipeline_matches_independent_raw_fixture_counts` and `test_export.py` verify stored counts, incomplete retrieval warning and export fields; UI shows both reported and expected aliases. |
| 14 | PASS | `decision_maker_connector` in `prompts.py`, `schemas/analysis.py`, and `test_fixture_seeded_identity_cases_and_synthetic_names`. |
| 15 | BLOCKED for final recording | Six-heading technical note and seven-minute recording plan complete. No real authorized input or uninterrupted recorded walkthrough was supplied. |

## Compliance checklist (items 1–9)

| # | Result | Evidence |
| --- | --- | --- |
| 1 | PASS | `python -m cli audit` and `http_policy.py` / `test_api_blocks_linkedin_hosts`; UI only offers user-clicked HTTPS source links. |
| 2 | PASS | `providers/registry.py`, `pipeline/runner.py` and `pipeline/orchestrator.py` route ingestion through `DataProvider`. |
| 3 | PASS | Label and `.invalid` host audit; `test_fixture_seeded_identity_cases_and_synthetic_names`. |
| 4 | PASS | `providers/base.py` and pipeline extraction sanitation; `test_sanitizer_redacts_before_truncating`, `test_api_mapping_and_sanitizer`. |
| 5 | PASS | Minimized schema, contact audit, and `test_comment_excerpt_limit_is_enforced_by_sqlite`. No deliberate private contact fields; regex cannot guarantee anonymization. |
| 6 | PASS | DB audit and `test_links_reject_missing_or_cross_run_parents`; controller also checks unlinked commenters before commit. |
| 7 | PASS | `.gitignore`, current `.env.example`, and tracked `.env` audit. |
| 8 | PASS | Source banner, mode table in README, and export source-label assertions in `test_export.py`. |
| 9 | PASS | Ranking was introduced at Stage/Step 5; see `8724aac` and `pipeline/ranking.py`. Earlier embedding and classification produce inputs, not the final ranking. |
