# Stage 5 — Hybrid ranking

Rank each commenter from stored Stage 4 outputs and the run's post links. Let `N` be the number of stored posts and `D` the number of **distinct** posts the commenter engaged with. Multiple comments on the same post do not increase `D`.

| Component | Points |
| --- | --- |
| Persona fit | `50 * (0.6 * llm_persona_score + 0.4 * sim_norm) * role_confidence` |
| Multi-school reach | `30 * [0, 0.4, 0.75, 1][multi_school_level]` |
| Engagement depth | `20 * (0.6 * repeat + 0.4 * comment_substance)` |

- `sim_norm = clamp((max_cosine - LOW) / (HIGH - LOW), 0, 1)`. `RANKING_SIM_LOW` and `RANKING_SIM_HIGH` default to `0.15` and `0.65`.
- `repeat = (D - 1) / (N - 1)` if `N > 1`, else `0`. If classification needs review, use `50 * sim_norm` for persona fit and `0` for reach; missing substance is `0`.
- Save the unrounded components and round their sum to two decimals. Sort by total descending, then distinct posts descending, then name ascending (PRD §5). Compare names case-insensitively, using exact name and stable identity key for identical sort keys. Assign contiguous ranks starting at 1.
- The explanation names the stored persona (with a review caveat if applicable), any supported role/organization, the highest point contribution, and the count: “commented on D of N posts.” Cite a verified excerpt or headline quote; if none is available, say so. For equal component points, prefer persona fit, then reach, then engagement.
- With `EXPLAIN_WITH_LLM=false`, all wording is deterministic. If enabled, structured output may select a quote but cannot supply new wording, entities, or numbers. An unsupported selection or unavailable model falls back to the deterministic explanation. The model never controls scores or sort order.
