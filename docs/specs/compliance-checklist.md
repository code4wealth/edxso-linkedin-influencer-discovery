---
name: linkedin-data-adapters
description: DataProvider adapter contract, dataset rules, and compliance checklist for the EDXSO LinkedIn discovery tool. Use when touching providers, the test dataset, dedupe, or audits.
---

# LinkedIn Data Adapters

Principle: LinkedIn has no public phrase-search or comment API. We never scrape. All data enters through DataProvider (modes: api | supplied | test).

Full contract: see docs/specs/linkedin-data-adapters.md (Section 1 of the Step 1 spec).

## Section 5 - Compliance checklist
1. No scraping or network access to linkedin.com: no Playwright/Selenium/Puppeteer, no requests/httpx calls to LinkedIn, no cookies, login automation, CAPTCHA/rate-limit evasion, or proxy rotation. Grep for these.
2. All post/comment data enters only through DataProvider implementations.
3. Test dataset is synthetic: all URLs on example.invalid; no real names, schools, or companies; data_source LABELED_TEST_DATASET at file level and in ProviderResult.
4. Sanitizer is applied on every provider output path (emails and phones redacted, text truncated).
5. Only allowed fields stored: display name, profile URL / provider ID, headline, public role/org/location, comment excerpt <=280 chars. No emails or phones.
6. Every comment traces to a post; schema forbids orphans and cross-run links.
7. No secrets committed; .env gitignored; .env.example current.
8. UI/docs/exports state the data source honestly.
9. No scoring or ranking logic exists before Step 5.
