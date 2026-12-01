# Technical Note — LinkedIn School Influencer Discovery Tool

> Template: fill every `[TODO]` after the build. Keep it factual and specific to what was actually implemented.

## 1. System Architecture
- Overview: [TODO one paragraph: input phrase → ranked, exportable leads]
- Diagram: [TODO insert diagram of stages 1–6 and DataProvider modes]
- Components: FastAPI backend, SQLite (SQLAlchemy/Pydantic), Typer CLI, Next.js frontend, LLM/embedding provider [TODO name + models]
- Pipeline stages and storage: [TODO map each stage to modules and tables `runs`, `posts`, `commenters`, `post_comment_links`]
- Design decisions: pluggable providers, idempotent stages, deterministic scoring, stored score components.

## 2. Data Retrieval and LinkedIn API Limitations
- LinkedIn provides no public API for phrase-based post search or comment extraction. [TODO cite the relevant LinkedIn documentation/terms]
- Scraping, browser/login automation, CAPTCHA bypass and rate-limit evasion are explicitly not implemented, and `cli audit` checks for them.
- Supported modes: (a) compliant third-party API [TODO vendor, terms reviewed], (b) user-supplied URLs + comment payloads, (c) labeled test dataset (`LABELED_TEST_DATASET`, no real identities).
- What was used for the demo: [TODO]
- Path to production: [TODO e.g., licensed data vendor, official partner program, customer-provided exports]

## 3. AI/ML Ranking Method
- Extraction: structured LLM classification (role, organization, location, persona, school-ecosystem signals) with Pydantic-validated JSON and evidence quotes.
- Semantic layer: embeddings [TODO model] compared with 8 persona anchors + school-ecosystem anchor; calibration bounds [TODO].
- Scoring: Persona Fit 50 / Multi-School Reach 30 / Engagement Depth 20 with formulas [TODO paste final formula].
- Explanations: 1–2 grounded sentences; validator against evidence.
- Evaluation: [TODO test results, example of semantic-only match, failure cases]
- Why not keyword-only: [TODO short rationale with example]

## 4. Privacy and Data Protection
- Data minimization: fields stored [TODO list]; excluded: emails, phones, private data.
- Retention: `RETENTION_DAYS=[TODO]`; `purge` command; delete-run endpoint.
- Test data is synthetic. Logs exclude secrets and full comments.
- Retention and consent follow applicable data-protection rules (e.g., GDPR/India DPDP Act as relevant); store only what the outreach use case needs: [TODO state basis, consent handling, how an individual can request deletion]
- Lawful basis / legitimate-interest considerations and opt-out handling for real data: [TODO]
- Access control for exports: [TODO]

## 5. Limitations
- Real-data coverage depends on the provider; fewer than 5 posts possible.
- LLM classification can err on sparse headlines; flagged via `needs_review` and confidence.
- Weak-identity dedupe may mis-merge or miss merges.
- No recency/time-decay or outreach status yet; no auth or multi-user support.
- [TODO anything else observed during testing]

## 6. Local Setup
```
git clone [TODO repo URL] && cd [TODO]
cp .env.example .env     # add LLM keys; keep DATA_MODE=test for the demo
cd backend && python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
cd ../frontend && npm install && npm run dev
python -m cli run --phrase "K12 B2B Sales" --mode test
pytest -q
```
