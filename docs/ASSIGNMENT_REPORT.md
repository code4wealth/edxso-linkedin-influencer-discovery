# EDXSO AI Intern Assignment — Project Status Report

**Project: LinkedIn School Influencer Discovery Tool**

The tool helps EDXSO find people who may be relevant to its school outreach. A user enters a topic such as `K12 B2B Sales`. The app finds matching posts from the selected data source, collects the people who commented, and ranks them by how closely their work fits EDXSO’s goals.

**Current status:** The MVP completed all six stages and both exports on a labeled test dataset. A separate private supplied run also completed using `local_only`. The demo recording is pending.

## What is done

| Stage | What works today |
| --- | --- |
| **1. Phrase input** | Enter a phrase in the web app or from the command line. The demo phrase is `K12 B2B Sales`. |
| **2. Post discovery** | Show up to five recent posts from the chosen source with links, authors, dates, and snippets where available. Supplied mode keeps eligible posts even if their snippet has only a partial match or none, and shows the match label. If no selected post matches, the run ends cleanly. |
| **3. Commenter extraction** | Read comments from the selected source and list each person once, even if they commented on several posts. Each person keeps links to every post they commented on. A missing profile link is shown as missing. |
| **4. AI analysis** | Read headlines and comment excerpts for evidence of roles such as school consultant, former principal, director, owner, trustee, education entrepreneur, or someone connected to several schools. Show role, organisation, and location when the source supports them. |
| **5. Ranking** | Give each person a score out of 100 and explain it from their headline or comments. Fallback scores are provisional; unavailable chat in `auto` marks affected rows **Needs review**. |
| **6. Results** | Browse, search, and filter the rankings. Open a profile or a post badge to see the source excerpts. Download CSV or JSON with the links between people, comments, and posts. |

### How the score works

The app uses chat to classify roles and embeddings to compare evidence against school-sector and unrelated examples. It can fall back independently to rules and local TF-IDF. It uses the same weights for every phrase:

- **50 points:** How closely the person’s role fits EDXSO’s target audience.
- **30 points:** Evidence that the person works with or advises multiple schools.
- **20 points:** How often and how meaningfully the person engaged across the discovered posts.

This lets a relevant advisor rank above a vendor who repeats the search phrase. The score estimates relevance; it does not verify someone’s role or influence.

### What the test showed

The `K12 B2B Sales` run returned **5 test posts, 76 comment records, and 50 unique commenters**. The full run took about **108 seconds** and completed AI analysis for all 50, with no results marked for review. One profile URL was missing and shown as such. The test advisor ranked **6th** and the unrelated vendor who repeated the phrase ranked **50th**. Both export formats matched the stored results.

All records were labeled `LABELED_TEST_DATASET`. A separate offline run reproduced the counts using `rules+local` and zero model calls. Offline checks passed **199 backend tests**, **2 frontend tests**, Ruff lint and format, frontend lint/build, local browser smoke, and all **10 CLI audit checks**. See the [technical note appendix](../TECHNICAL_NOTE.md#appendix-test-run-evidence) for evidence.

### What the real sample showed

The author manually collected the sample with their own LinkedIn account, without scraping or EDXSO verification. The tool ingested **5 supplied post records, 57 comments and replies, and 53 unique commenters**, all with a supplied profile URL. Four post snippets matched all search terms; one matched some. The supplied URLs have not been independently verified as post permalinks. Dates are approximate and reported comment totals were absent, so freshness and completeness on LinkedIn are unverified.

The `SUPPLIED` CLI run completed with `local_only` in 0.16 seconds. It made **zero model calls**, used `rules+local`, and wrote both exports privately. All **57** link IDs reconciled between SQLite, CSV, and both traceability views in JSON. The prepared input was unchanged.

| Post (newest first by supplied date) | Match | Retrieved comments and replies | Reported total / comparison |
| --- | --- | ---: | --- |
| P1 | `tokens_all` | 11 | Unknown / unverified |
| P2 | `tokens_all` | 4 | Unknown / unverified |
| P3 | `tokens_all` | 23 | Unknown / unverified |
| P4 | `tokens_partial` | 12 | Unknown / unverified |
| P5 | `tokens_all` | 7 | Unknown / unverified |

**Warnings:** one partial match, five unverified totals, and reduced analysis quality. All scores are provisional. The lack of `needs_review` flags in `local_only` does not imply model or human validation.

| Baseline ranking measure | Result |
| --- | --- |
| Unique commenters | 53 |
| Minimum / median / maximum | 0.00 / 0.00 / 25.50 |
| Scores ≥75 | 0 |
| Persona counts | `consultant_advisor`: 1; `other`: 52; all seven remaining target personas: 0 |
| Profile URL / role / organization / location coverage | 53 / 1 / 0 / 0 out of 53 |
| Top 10 | Rank 1: `consultant_advisor`, 25.50. Ranks 2–10: `other`, 0.00 each. |
| Recognized target ranks | 1 |

No `other` row outranked the recognized target. Rank 1 received 25.50 persona-fit points and zero reach or engagement points. Each `other` row had zero points in all three components and appeared on one distinct post. Their order within the tie came from name and identity sort keys, so rank 2 is no stronger a lead than rank 53. `other` means the rules did not recognize sufficient target-role evidence; it does not verify an unrelated role. With most posts described as hiring posts, the source can offer weak evidence even for relevant people.

#### Rerun with improved local scoring

The baseline awarded no repeat credit because all 53 commenters appeared on exactly one distinct post. It also awarded no substance credit because that credit required a target-role claim in a comment. The local similarity formula suppressed margins at or below 0.05 and multiplied even positive scores by role confidence, which was zero for all 52 `other` rows. The revised rules and scoring were validated on labeled synthetic profiles before one private rerun.

| Measure | Rerun result |
| --- | --- |
| Minimum / median / maximum score | 0.00 / 2.15 / 35.71 |
| Distinct scores / scores ≥75 | 43 / 0 |
| Organization / location present | 18 / 0 out of 53 |
| Positive engagement / multi-post commenters | 17 / 0 |
| Evidence levels | 10 supported, 4 partial, 39 insufficient, 0 clear non-match |

| Persona | Count | Target ranks |
| --- | ---: | --- |
| `school_director_owner` | 3 | 1, 6, 10 |
| `decision_maker_connector` | 5 | 2, 3, 5, 8, 9 |
| `consultant_advisor` | 1 | 4 (previously 1) |
| `trustee` | 1 | 7 |
| `other` | 43 | — |
| All four remaining target personas | 0 | — |

All ten target labels appear in the top ten. The rerun made zero model requests, and both private exports reconciled with the 57 stored comment links. Scores and rule classifications remain provisional.

## How this matches the assignment

| Requirement | Status |
| --- | --- |
| Working MVP, any phrase via UI or CLI, all six stages | **Verified locally.** The [fresh-clone check](../TECHNICAL_NOTE.md#fresh-clone-verification) covered the UI demo and CLI/API runs for `school leadership` and `cricket coaching` in test and supplied modes. |
| Five posts and all commenter profile links | **Verified against supplied inputs.** The test run showed five posts and all 50 distinct commenter records, one with a missing profile URL. The real file supplied 53 profile URLs. Live coverage and freshness are unverified. |
| Relevant AI ranking, supported profile fields, and explanations | **Verified on the labeled dataset.** All 50 were classified, and the advisor ranked above the unrelated vendor. Real-world ranking quality is unverified. |
| CSV and JSON with post-to-commenter links | **Verified on labeled and private inputs.** The labeled demo attachments and the matching saved run are available locally under `backend/exports/demo/b9/`. Both private downloads remain untracked. |
| Responsible data access | **Implemented.** Source labels, adapters, redaction and purge are in place. Confirm permissions for any further processing or recording of real data. |
| GitHub source and local setup | [Source repository on `code4wealth/master`](https://github.com/code4wealth/edxso-linkedin-influencer-discovery/tree/master) and [local setup](../README.md#local-setup-windows-powershell). |
| Short technical note and 5–10 minute demo | **Technical note complete.** The [seven-minute demo plan](DEMO.md) is ready; record and attach the video. |

## Local Git exposure check

| Scope | Private data, runtime credentials, or private exports detected? |
| --- | --- |
| Current tracked paths and contents | No |
| Local Git history | No |

The history check covered 46 commits reachable from local refs or reflogs and one historical ZIP. It checked paths, credential patterns, and data files for LinkedIn profile and post records. Remote state was not queried.

## What is left

1. Confirm the five post permalinks and obtain authorized comment and reply totals where available. Run model-backed analysis on the authorized sample and review the classifications. The current real-data run is a provisional offline run.
2. Record the walkthrough, attach its matching labeled CSV and JSON, and submit the repository and video links. If submission requires a copy under `gjnjn-web`, that repository requires separate write access.

## Data access and privacy

LinkedIn does not offer a public API for general phrase-based post search and comment retrieval. The app uses a clearly labeled test dataset, authorised supplied files, or a configured licensed provider. Pasting post URLs alone does not retrieve comments; the matching comment records must be supplied. The app does not scrape LinkedIn or automate login.

The app stores limited profile details and short excerpts, removes emails and phone numbers from comment text, and supports deleting old runs. Before a real-data run, confirm that collection, AI processing, any recording, and retention are permitted. Downloaded exports need to be removed separately when their retention period ends.

**Project links:** [Local setup and source modes](../README.md) · [Technical note](../TECHNICAL_NOTE.md) · [Test evidence](ASSIGNMENT_TRACEABILITY.md) · [Demo plan](DEMO.md)
