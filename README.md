# EDXSO LinkedIn School Influencer Discovery Tool

**Status: Step 1 — synthetic data adapter.** `DATA_SOURCE: LABELED_TEST_DATASET` is the only available source. Its records are fictional; the adapter does not connect to LinkedIn or any other service. The pipeline, `api` and `supplied` modes, ranking, exports, retention enforcement, and UI are not implemented yet. See [PRD.md](PRD.md), [CLAUDE.md](CLAUDE.md), and the [data adapter contract](docs/specs/linkedin-data-adapters.md).

## Run locally

With Python 3.12 or newer, copy `.env.example` to `.env` at the repo root if you want to override defaults. From `backend/`, using a virtual environment:

```sh
python -m pip install -e ".[dev]"
python -m alembic upgrade head
python -m uvicorn app.main:app --port 8000
```

`GET http://localhost:8000/health` returns `{"status":"ok"}`. This is a liveness check, not a database readiness check. Alembic creates the SQLite database locally; relative `DATABASE_PATH` values are resolved from the repo root.

```sh
python -m cli --help
python -m pytest -q
ruff check .
ruff format --check .
```

The `run`, `export`, `list-runs`, `purge`, and `audit` commands are stubs. In particular, the `audit` stub exits nonzero; it does not certify compliance.

The Python registry (`app.providers.registry.get_provider`) uses `DATA_MODE` unless a mode is passed explicitly. The `test` mode reads the local [synthetic fixture](backend/data/test_dataset/README.md), configurable with `TEST_DATASET_PATH` relative to the repo root.

SQLite rejects links between records from different runs and deletes all run data when a run is deleted. Step 2 will enforce the remaining traceability rule: commenters and their links must be saved together so no commenter is left without a post.
