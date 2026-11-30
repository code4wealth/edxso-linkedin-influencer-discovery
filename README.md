# EDXSO LinkedIn School Influencer Discovery Tool

**Status: Step 6 - local API and CLI through ranking.** The offline fixture is always labeled `LABELED_TEST_DATASET`. The other adapters require lawfully obtained files (`SUPPLIED`) or licensed vendor access (`API`); the tool never connects to LinkedIn directly. Exports and the results UI are not implemented yet.

## Run locally

With Python 3.12 or newer, copy `.env.example` to `.env` at the repo root if you want to override defaults. From `backend/`, using a virtual environment:

```sh
python -m pip install -e ".[dev]"
python -m alembic upgrade head
python -m uvicorn app.main:app --port 8000 --no-access-log
```

`GET http://localhost:8000/health` returns `{"status":"ok"}`. This is a liveness check, not a database readiness check. Alembic creates the SQLite database locally; relative `SQLITE_DB_PATH` values are resolved from the repo root.

```sh
python -m cli --help
python -m pytest -q
ruff check .
ruff format --check .
```

With compatible chat and embedding settings in the repository-root `.env`, run `python -m cli run --phrase "K12 B2B Sales" --mode test`. Use `list-runs` to see saved runs, `purge --run-id ID` to remove one, or `purge` to apply `RETENTION_DAYS`. `python -m cli audit` checks the source, dataset, and database and exits nonzero on failure. Export commands and routes are reserved for Step 7.

Run endpoints are documented at `/docs`. For supplied mode, send `supplied_data` inline or post the JSON payload to `/api/runs/{id}/supplied` once the run is `awaiting_data`. Keep the unauthenticated API bound to localhost; it is not intended for public deployment.

The Python registry (`app.providers.registry.get_provider`) uses `DATA_MODE` unless a mode is passed explicitly. The `test` mode reads the local [synthetic fixture](backend/data/test_dataset/README.md), configurable with `TEST_DATASET_PATH` relative to the repo root.

- `supplied`: set `SUPPLIED_FILE_PATH` to a JSON file ([placeholder template](backend/data/supplied/template.json)) or a directory containing `posts.csv` and `comments.csv`. Comments are required; URLs alone cannot be used to fetch them. `SuppliedProvider` also accepts an inline dict from the caller.
- `api`: configure a licensed vendor base URL, bearer key, search path (GET `phrase`, `limit`), and comment path (GET `post_url`, optional `post_id`). Set `DATA_PROVIDER_FIELD_MAPPING` as JSON, with `posts` and `comments` objects mapping expected fields to dotted vendor paths. An optional `_items` path selects the array, e.g. `{"posts":{"_items":"data.items","url":"permalink"}}`. The endpoints must return all intended items in their responses; if the vendor caps data, reported counts expose gaps. No redirects are followed. A 429 is retried once after `Retry-After` (delays over 60 seconds are left to the caller).
- Adapter phrase labels are `exact`, `variant` (case/hyphen-normalized), and `none`. Discovery never stores `none` candidates.

The Python runner `app.pipeline.runner.run_stages_1_to_3` ingests posts, deduplicates commenters, and saves links in one transaction. Pass the returned `run_id` to rerun without creating duplicates. The runner checks for unlinked commenters before committing, and SQLite rejects links across runs. See the [pipeline spec](docs/specs/pipeline-stages-1-3.md).

Run `app.pipeline.analysis.analyze_run(session, run_id)` after ingestion to store semantic similarity, persona classifications, and verified evidence quotes. Configure the `LLM_*` and `EMBEDDING_*` connection settings in `.env` to use compatible endpoints. Only sanitized headlines and excerpts plus optional post context are sent; use services authorized to process the supplied data. Tests use a fake transport and require no credentials. Migration `0003_analysis` adds analysis metadata and a run-scoped cache, so unchanged reruns do not repeat requests.

Run `app.pipeline.ranking.rank_run(session, run_id)` after analysis. It returns commenters in rank order and stores the component scores, total, rank, and grounded explanation for each. Ranking itself makes no requests by default. See the [ranking spec](docs/specs/ranking.md) and [technical note](TECHNICAL_NOTE.md) for formulas, configuration, and limitations.
