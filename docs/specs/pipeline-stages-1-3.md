## B. STEP 2: Pipeline stages 1-3 (phrase -> posts -> commenters, dedupe, links)
Scope: ONLY this step. No supplied/API provider (Step 3), no AI analysis or ranking (Steps 4-5), no routes or CLI wiring (Step 6), no export (Step 7), no frontend.
Use the existing Step 0 DB models (inspect them first). If a needed column is missing, add a migration and tell me exactly what you added and why.
Save this spec verbatim to `docs/specs/pipeline-stages-1-3.md`.

Files: `backend/app/pipeline/{discovery.py, extraction.py, dedupe.py, runner.py}` plus schemas as needed.

**Stage 1, phrase input**
- Trim and collapse whitespace. Reject empty phrases and phrases over 200 chars with a clear error. Default phrase is "K12 B2B Sales".
- Create a `run` row with phrase, data_source (from the provider), status, and timestamps.

**Stage 2, post discovery** (`discovery.py`)
- Call `provider.discover_posts(phrase, limit=5)`. Persist posts to the run: url, author, posted_at, snippet, expected_comment_count, phrase_match.
- Dedupe posts by normalized URL within the run. Keep newest-first order.
- Persist provider warnings on the run. If fewer than 5 posts, record a run-level warning; never pad.

**Stage 3, commenter extraction, dedupe, links** (`extraction.py`, `dedupe.py`)
- Call `provider.fetch_comments(posts)`. Record per-post retrieved vs expected counts. Persist a completeness warning when retrieved < expected.
- Identity key priority:
  1. normalized profile URL: lowercase scheme and host, strip `www.`, drop query string and fragment, drop trailing slash, lowercase the path.
  2. else commenter_provider_id.
  3. else normalized `name + headline` (casefold, collapse whitespace), flagged `weak_identity=true`.
- Never merge across key types. Same name with different headlines and different identity keys = different people.
- Merge policy: one `commenter` row per identity key per run. Keep the first non-empty display name and the most recently seen non-empty headline. Document this in the spec file.
- One `post_comment_links` row per (commenter, post). If the same person commented several times on one post, keep a single link with the first comment excerpt (<=280 chars) and a comment count if a column exists; otherwise document your choice.
- Traceability invariants, enforced in code and tests: no commenter without >=1 link; no link whose post or commenter is outside the run.

**Runner** (`runner.py`)
- `run_stages_1_to_3(session, phrase, provider) -> RunSummary` (run_id, counts, warnings). Record per-stage status.
- Idempotent and re-runnable: re-running for the same run_id must not duplicate posts, commenters, or links. Atomic: on failure, roll back and mark the run `failed` with the reason.

**Tests** (no network; reuse the socket-blocking fixture)
- Phrase validation: empty, whitespace-only, too long, space collapsing.
- URL normalizer: tracking params, trailing slash, case, `www.`.
- Dedupe unit tests: the seeded URL-variant pair merges; the same-name-different-headline pair does not merge; the weak-identity record is kept and flagged; the merge policy works.
- End-to-end against TestProvider. Compute expected numbers independently from the raw dataset JSON inside the test (do NOT hardcode): 5 posts, distinct commenters, distinct (commenter, post) pairs. Assert they match the DB. Assert the 3-post person has 3 links and the 2-post person has 2.
- The completeness warning fires only for the seeded post (16/18). The `variant` post is flagged. Warnings are persisted.
- Idempotency: running twice for the same run_id leaves counts unchanged. Failure rollback test.
- Invariants: no orphan commenters; cross-run links rejected.

**Done when**
- `ruff check . && ruff format --check .` clean; `pytest -q` green, including all earlier tests.
- Commit: `feat: add pipeline stages 1-3 with dedupe and traceability`. Working tree clean.
- Report: audit results from Part A; files added; test count; a table with posts, raw comment records, distinct commenters, links, merged groups, weak-identity count, warnings; any schema changes or deviations.
- Then STOP. Do not start Step 3. I'll reply "continue".

### Implementation notes

- Discovery keeps the newest record per normalized URL (undated posts last); the adapter still receives the original selected records to fetch comments. `none` is not a qualifying match per the PRD. Expected counts are stored in the existing `comment_count_reported` field.
- “First” and “most recently seen” refer to provider output order: keep the first non-empty display name and last non-empty sanitized headline, and use the first sanitized comment excerpt and timestamp for each commenter–post pair. A merged group is an identity with more than one raw comment record, whether on the same or different posts.
- There is no per-link count column. Keep one link per commenter–post pair; count all raw records in `posts.comments_retrieved` and the run summary, including repeated comments on the same post.
- The runner owns the transaction on a dedicated session. Rerun a record with `run_id=summary.run_id`; existing row IDs are retained for unchanged identities, posts, and links. A failed attempt rolls back all ingestion writes, then commits only failure metadata and a safe reason. On a failed rerun, the previous snapshot remains intact.
