# Stage 5 — Hybrid ranking

Rank each commenter from stored Stage 4 outputs and the run's post links. Let `N` be the number of stored posts and `D` the number of **distinct** posts the commenter engaged with. Multiple comments on the same post do not increase `D`.

| Component | Points |
| --- | --- |
| Persona fit | `50 * (0.6 * llm_persona_score + 0.4 * sim_norm) * role_confidence` |
| Multi-school reach | `30 * [0, 0.4, 0.75, 1][multi_school_level]` |
| Engagement depth | `20 * (0.6 * repeat + 0.4 * comment_substance)` |

- The margin is the maximum school/persona cosine minus the maximum non-school cosine. `sim_norm = clamp((margin - 0.05) / 0.50, 0, 1)`; see the [technical note](../../TECHNICAL_NOTE.md) for calibration.
- `repeat = (D - 1) / (N - 1)` if `N > 1`, else `0`. If classification needs review, use `20 * sim_norm` for provisional persona fit and `0` for reach and comment substance.
- Save the unrounded components and round their sum to two decimals. Sort by total descending, then distinct posts descending, then name ascending (PRD §5). Compare names case-insensitively, using exact name and stable identity key for identical sort keys. Assign contiguous ranks starting at 1.
- A non-`other` classification without a verified source quote is reduced to `other` with zero role confidence, LLM fit, and reach; the scoring formula itself is unchanged. Explanations for `other` quote the headline when present and explain the non-match using a bounded category grounded in that headline, or state what the available text does not establish. Match explanations cite verified text and show the strongest component and post count. For equal component points, prefer persona fit, then reach, then engagement.
- With `EXPLAIN_WITH_LLM=false`, all wording is deterministic. If enabled, structured output may select a quote but cannot supply new wording, entities, or numbers. An unsupported selection or unavailable model falls back to the deterministic explanation. The model never controls scores or sort order.
