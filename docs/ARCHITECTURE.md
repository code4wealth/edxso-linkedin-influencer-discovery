# Architecture

The Next.js workspace and Typer CLI share a Python pipeline and a local SQLite database. The CLI calls the pipeline directly. The workspace starts a run through FastAPI and polls by run ID; it reads ranked results and downloads from the same stored snapshot as the CLI.

```mermaid
flowchart LR
    UI[Next.js workspace and Copilot] --> API[FastAPI]
    CLI[Typer CLI] --> Pipeline[Run orchestrator]
    API --> Pipeline
    Pipeline --> Provider[DataProvider]
    Provider --> Test[Labeled fixture]
    Provider --> Supplied[Supplied JSON or CSV]
    Provider --> Vendor[Configured licensed API]
    Pipeline --> Analysis[Analysis and ranking]
    Analysis --> Local[Rules and TF-IDF]
    Analysis --> Models[Optional chat and embeddings]
    Pipeline --> DB[(SQLite)]
    DB --> Results[Result views and CSV/JSON snapshot]
    Results --> API
    Results --> CLI
```

## Six stages

| Stage | Inputs | Outputs | Code |
| --- | --- | --- | --- |
| **1. Phrase input** | Phrase, mode, post limit, optional supplied data | Normalized phrase; run ID, provenance and queued or awaiting-data status | [`runner.py`](../backend/app/pipeline/runner.py), [`orchestrator.py`](../backend/app/pipeline/orchestrator.py), [`routes/runs.py`](../backend/app/routes/runs.py), [`cli`](../backend/cli/__init__.py) |
| **2. Post discovery** | Phrase, limit, active provider | Up to the newest eligible posts, sanitized snippets, phrase matches and warnings | [`discovery.py`](../backend/app/pipeline/discovery.py), [`providers`](../backend/app/providers) |
| **3. Commenter extraction** | Selected provider posts and returned comment records | Deduplicated people; post/comment links, safe excerpts, counts and completeness warnings | [`extraction.py`](../backend/app/pipeline/extraction.py), [`dedupe.py`](../backend/app/pipeline/dedupe.py), [`privacy.py`](../backend/app/privacy.py) |
| **4. Analysis** | Sanitized evidence and K–12 and non-school anchors | Structured persona, supported profile facts, evidence, confidence, similarity, method and review state | [`analysis.py`](../backend/app/pipeline/analysis.py), [`llm`](../backend/app/llm), [`schemas/analysis.py`](../backend/app/schemas/analysis.py) |
| **5. Ranking** | Analysis signals and distinct-post counts | Stored score components, total, deterministic rank and evidence-based explanation | [`ranking.py`](../backend/app/pipeline/ranking.py), [ranking spec](specs/ranking.md) |
| **6. Results and exports** | Committed run and stable post, commenter and link IDs | Ranked filters and source drawer; queryable API results and CSV/JSON downloads | [`schemas/results.py`](../backend/app/schemas/results.py), [`export.py`](../backend/app/pipeline/export.py), [`frontend/app`](../frontend/app) |

Stage 6 reads the committed snapshot on demand. Persisted execution stages are 1–5. If no retained post matches, stages 4–5 are skipped and no ranked export is produced; supplied and API runs still retain posts and extracted links. A mixed-match run analyzes the commenters from every retained post. On a pipeline error, the orchestrator rolls back data writes and publishes a safe failure message. Resume retries review rows and re-ranks the same run while retaining its similarity method.

## Module boundaries and storage

- [Providers](specs/linkedin-data-adapters.md) are the only ingestion entry points. They validate records, assign source provenance, and report counts and pagination gaps. App code does not make requests to LinkedIn; the vendor adapter uses only configured service endpoints.
- [Analysis](../backend/app/pipeline/analysis.py) resolves chat and similarity independently. `local_only` disables every model request. Chat output must validate against a Pydantic schema, and evidence must be supported by source text. The run records the method used and reduced-quality outcomes.
- [SQLAlchemy models](../backend/app/db/models.py) and [Alembic migrations](../backend/migrations/versions) define the database. The [schema snapshot](schema.sql) is the DDL from an empty, migrated SQLite database. To refresh it, upgrade a fresh temporary database and read the non-null `sql` entries from `sqlite_schema`; retain comments without adding any table data.

```mermaid
erDiagram
    RUNS ||--o{ POSTS : contains
    RUNS ||--o{ COMMENTERS : scopes
    RUNS ||--o{ POST_COMMENT_LINKS : scopes
    POSTS ||--o{ POST_COMMENT_LINKS : receives
    COMMENTERS ||--|{ POST_COMMENT_LINKS : writes
    RUNS ||--o{ LLM_CACHE : owns
```

Post URLs and identity keys are unique within a run. Links use the run ID in both parent foreign keys so a post and a person from different runs cannot be joined. Purge cascades through the four dependent tables. Exports carry the same link IDs in CSV and both JSON views; they are files and must be deleted separately.
