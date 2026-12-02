# Assignment traceability

Offline suite: 199 pytest tests passed with no skips or warnings, plus two frontend tests, Ruff lint/format, frontend lint/build, and CLI audit (10/10). See the [technical note appendix](../TECHNICAL_NOTE.md#appendix-test-run-evidence) for synthetic evidence and aggregate private run results.

## Deliverables

| Requirement | Evidence |
| --- | --- |
| Local MVP and source repository | [Source on `code4wealth/master`](https://github.com/code4wealth/edxso-linkedin-influencer-discovery/tree/master), [setup, API and CLI](../README.md), [architecture](ARCHITECTURE.md), and [migration-derived schema](schema.sql). |
| Lawful access, distinct data modes and no fabricated real profiles | [`providers`](../backend/app/providers), [fixture description](../backend/data/test_dataset/README.md), and source banner in [`page.tsx`](../frontend/app/page.tsx). The author manually supplied a sample used for offline ingestion and provisional local ranking. Licensed provider retrieval was tested with mocks. |
| Explainable hybrid ranking and target personas | [Technical note](../TECHNICAL_NOTE.md), [ranking spec](specs/ranking.md), `test_analysis.py` and `test_ranking.py`. |
| Traceable CSV and JSON | [`export.py`](../backend/app/pipeline/export.py), [integrity tests](../backend/tests/test_export_integrity.py), and [fresh-clone export reconciliation](../TECHNICAL_NOTE.md#fresh-clone-verification). The saved labeled demo and its exports are ready locally. |
| 5–10 minute demo and short technical note | [Seven-minute demo plan](DEMO.md) and [technical note with logs](../TECHNICAL_NOTE.md). Recording and submission attachments are pending. |

## Assignment acceptance — `K12 B2B Sales` (PRD §10, items 1–11)

| # | Result | Evidence |
| --- | --- | --- |
| 1. CLI completes and prints summary | Pass | `make discover-demo` completed as `LABELED_TEST_DATASET`, reporting 5 posts, 76 links, 50 commenters and zero model calls. See [`test_interfaces.py`](../backend/tests/test_interfaces.py). |
| 2. Exactly five labeled posts and post fields | Pass | [`test_providers.py`](../backend/tests/test_providers.py) checks the five labeled posts; [`test_export_integrity.py`](../backend/tests/test_export_integrity.py) reconciles their persisted fields and provenance against both export formats. |
| 3. Three-post commenter deduplicated | Pass | `test_exports_preserve_snapshot_and_traceability` in [`test_export.py`](../backend/tests/test_export.py) verifies one identity with three source links in SQLite and exports. |
| 4. No commenter or link orphans | Pass | CLI audit and the [composite foreign keys](schema.sql). [`test_database.py`](../backend/tests/test_database.py) rejects missing and cross-run parents. |
| 5. Validated role, organization, location, persona and signals | Verified on synthetic and mocked inputs | Earlier model-backed synthetic run classified 50/50. [`test_analysis.py`](../backend/tests/test_analysis.py) checks schema validation and grounded profile facts. Unsupported values remain `null`; `local_only` results are provisional. |
| 6. Reproducible score; target persona outranks unrelated role | Verified on synthetic inputs | [`test_ranking.py`](../backend/tests/test_ranking.py) checks stored totals, four target personas outranking both negative controls, and persona-independent engagement. In the built-in fixture, advisor #3 outranked vendor #35 under `rules+local`. |
| 7. Semantic match without obvious keywords | Verified on synthetic inputs | `test_semantic_only_advisor_outranks_keyword_stuffing` in [`test_analysis.py`](../backend/tests/test_analysis.py); earlier model-backed run advisor #6 vs vendor #50. |
| 8. Grounded one- or two-sentence explanations | Pass on fixtures | `test_explanations_filter_unsupported_evidence_and_facts` checks evidence against source text. [Export reconciliation](../backend/tests/test_export_integrity.py) verifies an explanation for every exported person. |
| 9. UI results, labeled source, expandable post links, CSV and JSON | Pass on localhost | Browser smoke exercised provenance, traceability, provisional and missing-link indicators, and downloads. [Export tests](../backend/tests/test_export.py) compare API downloads against the same snapshot. |
| 10. No scraping or automated sign-in | Pass | CLI audit 10/10, [service endpoint policy](../backend/app/http_policy.py), and blocked-host tests in [`test_live_adapters.py`](../backend/tests/test_live_adapters.py). |
| 11. Supplied input and graceful unconfigured API | Pass | [`test_interfaces.py`](../backend/tests/test_interfaces.py) verifies file input, upload, inline input, and unconfigured API rejection. The [fresh-clone checks](../TECHNICAL_NOTE.md#fresh-clone-verification) ran both alternate phrases through CLI file input and localhost API inline input. Vendor retrieval was mocked. |

### Additional PRD checks

| PRD item | Result | Evidence |
| --- | --- | --- |
| 12. Match levels and recency | Pass within source | `test_phrase_match_levels` and `test_supplied_limits_by_date_even_when_newest_post_does_not_match`; five labels in the UI and exports. Approximate dates do not establish LinkedIn-wide freshness. |
| 13. Comment completeness | Pass on fixtures | `test_vendor_completeness_and_missing_links_reach_api_and_exports` verifies matching, mismatched and unverified counts. All reported totals are unknown in the private sample. |
| 14. Decision-maker connector | Pass on fixtures | `decision_maker_connector` in [`prompts.py`](../backend/app/llm/prompts.py) and [`analysis.py`](../backend/app/schemas/analysis.py), and the seeded fixture checks. |
| 15. Technical note and demo | Recording pending | [Technical note](../TECHNICAL_NOTE.md) and [seven-minute plan](DEMO.md); submit the recording and matching labeled downloads together. |

## Compliance checklist (items 1–9)

| # | Result | Evidence |
| --- | --- | --- |
| 1 | PASS | `python -m cli audit` and `http_policy.py` / `test_api_blocks_linkedin_hosts`; UI only offers user-clicked HTTPS source links. |
| 2 | PASS | `providers/registry.py`, `pipeline/runner.py` and `pipeline/orchestrator.py` route ingestion through `DataProvider`. |
| 3 | PASS | Label and `.invalid` host audit; `test_fixture_seeded_identity_cases_and_synthetic_names`. |
| 4 | PASS | [`privacy.py`](../backend/app/privacy.py), provider validation, and ingestion sanitation; `test_sanitizer_redacts_before_truncating` and `test_api_mapping_and_sanitizer`. |
| 5 | PASS | Minimized schema, contact audit, and `test_comment_excerpt_limit_is_enforced_by_sqlite`. No deliberate private contact fields; regex cannot guarantee anonymization. |
| 6 | PASS | DB audit and `test_links_reject_missing_or_cross_run_parents`; controller also checks unlinked commenters before commit. |
| 7 | Pass on local audit | `.gitignore`, current `.env.example`, and tracked-path and credential-pattern checks. The local history scan covered 46 commits, including reflogs and an archived ZIP, and found no evidence of private inputs, exports, or credentials. |
| 8 | PASS | Source banner, mode table in README, and export source-label assertions in `test_export.py`. |
| 9 | Pass | [`analysis.py`](../backend/app/pipeline/analysis.py) produces inputs; [`ranking.py`](../backend/app/pipeline/ranking.py) computes scores at stage 5. The parent of `8724aac` contains Stage 4 analysis but predates the Stage 5 ranking module. |
