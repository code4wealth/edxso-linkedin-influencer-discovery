# EDXSO LinkedIn School Influencer Discovery Tool

**Status: Step 0 — backend scaffold.** No post or commenter data is fetched or bundled. The provider modes, ranking, exports, retention enforcement, and UI are not implemented yet. [PRD.md](PRD.md) describes the planned workflow and [CLAUDE.md](CLAUDE.md) defines the access and data-handling rules.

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

SQLite rejects links between records from different runs and deletes all run data when a run is deleted. Step 2 will enforce the remaining traceability rule: commenters and their links must be saved together so no commenter is left without a post.
