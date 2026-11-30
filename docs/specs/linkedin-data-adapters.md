## 1. Adapter spec (source of truth)
Principle: LinkedIn has no public phrase-search or comment-retrieval API. We never scrape. All data enters through `DataProvider`. Modes: `api` (licensed/compliant third-party provider), `supplied` (user-supplied post URLs + exported comments), `test` (labeled synthetic dataset).

Pydantic v2 models in `backend/app/schemas/provider.py`:
- PostRecord: url:str, author_name:str, posted_at:datetime|None, snippet:str (truncate to 300), provider_ref:str|None, expected_comment_count:int|None, phrase_match: Literal["exact","variant","none"]="exact"
- CommentRecord: post_url:str, commenter_name:str, commenter_profile_url:str|None, commenter_provider_id:str|None, headline:str|None, comment_text:str (truncate to 280), commented_at:datetime|None
- ProviderResult: data_source: Literal["API","SUPPLIED","LABELED_TEST_DATASET"], warnings: list[str]

`backend/app/providers/base.py`:
- Exceptions: ProviderNotConfigured, ProviderDataError.
- Abstract DataProvider: `name: str`; `is_configured() -> bool`; `discover_posts(phrase, limit=5) -> tuple[list[PostRecord], ProviderResult]`; `fetch_comments(posts) -> tuple[list[CommentRecord], ProviderResult]`.
- Shared boundary sanitizer: strip emails and phone numbers from comment_text and headline (regex), normalize whitespace, drop control chars, truncate. Add a warning with the redaction count to ProviderResult.
- Rules:
  - Return fewer than `limit` posts rather than fabricate (add a warning).
  - Posts are returned most-recent-first.
  - A snippet without the exact phrase gets phrase_match="variant" (case/hyphen-insensitive, e.g. "K-12 B2B sales") or "none", plus a warning.
  - Warn when retrieved comments for a post < expected_comment_count.
  - Flag (do not drop) comments with no profile URL and no provider ID.

`backend/app/providers/registry.py`: `get_provider(mode)` reads Settings `DATA_MODE` (api|supplied|test). Only `test` works now; `api` and `supplied` raise NotImplementedError("Implemented in Step 3"); unknown mode raises a clear error. Do NOT create the API or supplied provider classes yet.

`backend/app/providers/test_provider.py` loads `backend/data/test_dataset/dataset.json` (path from Settings, overridable in tests; add TEST_DATASET_PATH to `.env.example` if you add it). Dataset shape:
{ "data_source": "LABELED_TEST_DATASET", "phrase": "K12 B2B Sales", "disclaimer": "Entirely synthetic. No real people. Not LinkedIn data.", "posts": [...], "comments": [...] }
The loader validates the whole file with Pydantic; every comment.post_url must exist in posts; errors are index-specific.
