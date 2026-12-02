# LinkedIn data adapter contract

All post and comment records enter through [`DataProvider`](../../backend/app/providers/base.py). LinkedIn has no public general-purpose phrase search or comment retrieval API. The app does not request LinkedIn pages or automate account access.

## Interface and records

- `is_configured() -> bool`: whether the adapter's required inputs are available.
- `discover_posts(phrase, limit=5) -> tuple[list[PostRecord], ProviderResult]`: select recent posts and return provenance and warnings.
- `fetch_comments(posts) -> tuple[list[CommentRecord], ProviderResult]`: return comments for the selected posts with counts and warnings.
- `ProviderNotConfigured` means inputs or credentials are missing. `ProviderDataError` signals invalid input or a failed retrieval.

The [Pydantic schemas](../../backend/app/schemas/provider.py) define these records:

| Record | Fields |
| --- | --- |
| `PostRecord` | Required `url`, `author_name`, `snippet`. Optional `author_headline`, `posted_at`, `provider_ref`, `expected_comment_count`, `data_source`. The adapter computes `phrase_match` during discovery. |
| `CommentRecord` | Required `post_url`, `commenter_name`, `comment_text`. Optional `commenter_profile_url`, `commenter_provider_id`, `headline`, `commented_at`, `data_source`. `weak_identity` is derived. |
| `ProviderResult` | `data_source` (`API`, `SUPPLIED`, or `LABELED_TEST_DATASET`), `warnings`, `comment_counts_reported` by post URL, and `comment_retrieval_unverified` (set of post URLs). |

Post snippets are capped at 300 characters and comment text at 280 (or a lower configured cap). Shared [sanitization](../../backend/app/privacy.py) removes contact details before truncation and persistence. The comment sanitizer reports redaction counts when present. A missing profile link and a weak identity are separate indicators. Use null for unknown or inconsistent dates when preparing supplied records.

## Selection and counts

Match precedence is `exact > variant > tokens_all > tokens_partial > none`, including K12 variants and compound hashtags. Test mode excludes `none`; supplied and licensed API modes retain eligible posts newest first up to the requested limit, including weak or unmatched posts, and warn about them. The pipeline canonicalizes post URLs within a run. The vendor additionally deduplicates across pages before applying the limit. Return fewer posts when necessary; never pad results.

`comments_retrieved` counts retrieved records, including replies if supplied. Compare it to the nullable source total, exposed as both `comment_count_reported` and `expected_comment_count`. Count differences generate warnings. Missing totals or uncertain retrieval show `completeness unverified`; equality confirms agreement with the source total only. Each retrieved comment has a link, including identical repeated comment rows.

## Providers

[`get_provider`](../../backend/app/providers/registry.py) uses an explicit mode or defaults to `DATA_MODE`.

| Mode | Input and behavior |
| --- | --- |
| `test` → `LABELED_TEST_DATASET` | `TEST_DATASET_PATH` defaults to the [built-in labeled fixture](../../backend/data/test_dataset/README.md). A dataset contains a provenance label, phrase, disclaimer, posts and comments with fictional identities and reserved URLs. The loader validates records and each comment's post reference. |
| `supplied` → `SUPPLIED` | JSON file, `posts.csv` + `comments.csv`, or API payload. JSON needs `phrase`, `posts`, and non-empty `comments`; the API supplies the run phrase if omitted. Comment references must match a supplied post URL. See the [supplied schema and example](../../README.md#supplied-json-and-csv). |
| `api` → `API` | Licensed vendor configured with `DATA_PROVIDER_BASE_URL`, `DATA_PROVIDER_API_KEY`, `DATA_PROVIDER_SEARCH_PATH`, and `DATA_PROVIDER_COMMENTS_PATH`. Requests use bearer auth; search passes `phrase` and `limit`, and comments pass `post_url` and optional `post_id` from `provider_ref`. An unconfigured provider returns a clear error. Tests use a mock transport. |

### Licensed pagination and mapping

- `DATA_PROVIDER_FIELD_MAPPING` uses `posts` and `comments` sections. Record field values are dotted paths; `_items` locates the list, and comments `_total` optionally locates the source total. Conflicting or malformed totals mark retrieval unverified.
- `_next_cursor` and `_next_page` locate continuation values (defaults `next_cursor` and `next_page`). `_cursor_param` and `_page_param` override the default query keys `cursor` and `page`. A next-page link supplies a token only for the configured endpoint; the original query and destination are preserved. Redirects are disabled.
- `DATA_PROVIDER_MAX_PAGES` caps each search or each post's comment retrieval (default 10, range 1–50). Repeated or invalid continuations, the page cap, or later-page failures preserve accepted pages and add a warning. A first-page failure ordinarily fails discovery; vendor backoff can instead halt later comment retrieval and mark it unverified.
- For `429` and `503`, retry at most twice and honor `Retry-After` within a total 60-second wait budget per page. If backoff cannot be honored or retries run out, stop further requests to that vendor for the run. Service URLs require HTTPS except HTTP on `localhost` or `127.0.0.1`.
