# Contributing

Use Python 3.12+, Node.js 20.9+, and GNU Make. Run commands from the repository root. On Windows with MinGW, use `mingw32-make` in place of `make`; the [README](README.md#local-setup-windows-powershell) also lists direct setup commands.

| Command | Purpose |
| --- | --- |
| `make setup` | Create `backend/.venv` and install backend development and frontend dependencies. |
| `make test` | Run backend pytest and frontend unit tests. |
| `make lint` | Check Ruff lint and formatting and run frontend ESLint. |
| `make format` | Apply the Python formatter. |
| `make coverage` | Run pytest and report backend line and branch coverage for `app` and `cli`. |
| `make run-api` | Apply migrations and start FastAPI on port 8000. |
| `make run-ui` | Start Next.js on port 3000 in a separate terminal. |
| `make discover-demo` | Run the built-in synthetic fixture with `local_only` and write CSV/JSON under `backend/exports/demo/`. |
| `make audit` | Audit the source tree and the database selected by `SQLITE_DB_PATH`. |

Before opening a pull request, run `make test`, `make lint`, `make coverage`, and `npm run build --prefix frontend`. To run the demo and audit independently of your normal data, set `SQLITE_DB_PATH` to a new temporary file, then run `make discover-demo audit`. CI runs these checks with synthetic data and mocked provider and model calls.

Export integrity tests always compare the CLI's CSV and JSON files against temporary SQLite runs, once with mocked models and once with `local_only`. They do not require a saved run or credentials.

Use synthetic people and `example.invalid` URLs in fixtures. Keep credentials, `real-data/`, SQLite databases, and generated exports out of Git. Route post and comment ingestion through the provider interface and preserve source labels and post-to-commenter links. If you change the schema, add an Alembic migration and verify it against an existing database fixture.

Code contributions are covered by the [MIT license](LICENSE). The license does not grant rights to independently sourced LinkedIn records or provider data.
