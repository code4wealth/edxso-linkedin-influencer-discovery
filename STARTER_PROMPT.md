# Starter Prompt for Claude Code

How to use: copy this project folder into a new git repo, open a terminal in the repo root, run `claude`, then paste the prompt below. Build one phase at a time; review and commit after each.

---

## PASTE THIS FIRST

```
You are building the EDXSO "LinkedIn School Influencer Discovery Tool".

Before writing any code, read these files fully: CLAUDE.md, PRD.md, and every file in .claude/agents/ and .claude/skills/. CLAUDE.md hard rules are binding: zero scraping, all data through the DataProvider interface, mandatory post-to-commenter traceability, PII minimization, structured JSON LLM outputs, hybrid embedding + LLM ranking with a deterministic formula.

Work in the linear build order from CLAUDE.md (steps 0–9). For each step:
1. State the step and a short plan (files you will create/change).
2. Delegate to the right subagent (ingestion-architect for steps 1–3 and 7, ai-ranking-engineer for 4–5), or do it yourself for scaffold/UI/glue.
3. Write code AND tests; run pytest, ruff (and npm lint/build for frontend).
4. Run the compliance-qa-auditor subagent and fix any BLOCKER.
5. Summarize what changed and the test results, make one conventional commit, then STOP and wait for my "continue" before the next step.

Start now with Step 0 only: scaffold backend/ (pyproject.toml, FastAPI app skeleton with /health, config.py reading .env, SQLAlchemy models for runs/posts/commenters/post_comment_links, DB session) and an empty Typer CLI with `run`, `export`, `list-runs`, `purge`, `audit` command stubs. Add .gitignore (include .env and the SQLite DB). Do not start frontend yet. Do not fetch any external data.
```

---

## FOLLOW-UP PROMPTS (one per step)

**Step 1 — Providers and test data**
```
Continue with Step 1. Use ingestion-architect and the linkedin-data-adapters skill. Implement the DataProvider interface, TestProvider, and the synthetic labeled dataset (5 posts, ~50 commenters, all seeded cases listed in the skill). SuppliedProvider and ApiProvider stay as stubs for now. Add tests. Then run compliance-qa-auditor.
```

**Step 2 — Stages 1–3**
```
Continue with Step 2: phrase validation, post discovery, commenter extraction, cross-post dedupe, post_comment_links. Orphan check must be 0. Add a pipeline runner for stages 1–3 callable from the CLI (`run --mode test` should print posts and unique commenter counts). Tests for every dedupe edge case.
```

**Step 3 — Supplied and API providers**
```
Continue with Step 3: full SuppliedProvider (JSON and CSV, line-numbered validation errors) with a sample file in backend/data/supplied/, and ApiProvider driven only by .env config with a field-mapping dict; it must raise ProviderNotConfigured when keys are absent. No network calls in tests.
```

**Step 4 — AI analysis**
```
Continue with Step 4 using ai-ranking-engineer and the k12-persona-ranking skill: llm/client.py (OpenAI-compatible, cached, retry once), embeddings vs persona anchors, structured CommenterAnalysis classification with evidence validation. Mock LLM/embeddings in tests. Include the semantic-only strong-match fixture.
```

**Step 5 — Ranking**
```
Continue with Step 5: deterministic ranking formula exactly per PRD §5, stored components, tie-breaks, and grounded 1–2 sentence explanations with a validator. Show me the score distribution on the test dataset and confirm clear persona matches outrank irrelevant commenters.
```

**Step 6 — API and CLI**
```
Continue with Step 6: all FastAPI endpoints from PRD §7 (background run with stage progress) and the full Typer CLI from PRD §8, including `audit` (static scan for scraping libraries, linkedin.com/licdn.com fetches, cookie/login patterns).
```

**Step 7 — Export**
```
Continue with Step 7 using export-and-demo-check: CSV and JSON exporters with post-to-commenter mapping, and automated integrity tests for all 10 checks in the skill.
```

**Step 8 — Frontend**
```
Continue with Step 8: Next.js (TypeScript) UI with phrase input (default "K12 B2B Sales"), mode selector, stage progress, persistent data-source banner, ranked results table (rank, name, role, org, location, persona, score breakdown, explanation, expandable post links), and CSV/JSON download buttons. Keep it clean and simple; no scraping-related UI.
```

**Step 9 — Audit, demo, docs**
```
Continue with Step 9: run compliance-qa-auditor for the full audit and fix all findings; run the demo script from export-and-demo-check end to end for "K12 B2B Sales" in test mode; generate exports into ./exports; fill every [TODO] in TECHNICAL_NOTE.md from the real implementation; update README quickstart so a fresh clone works. Give me a final deliverables checklist.
```

---

## Useful control prompts
- Review only: `Do not write code. Review the current state against PRD §10 and list gaps.`
- Compliance check anytime: `Run compliance-qa-auditor on the whole repo and report BLOCKERs.`
- Resume after a break: `Read CLAUDE.md and git log, tell me which build step we are on, and propose the next one.`
