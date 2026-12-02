# Stage 5 — Hybrid ranking

Rank each commenter from stored Stage 4 outputs and the run's post links. Let `N` be the number of stored posts and `D` the number of **distinct** posts the commenter engaged with. Multiple comments on the same post do not increase `D`.

| Component | Points |
| --- | --- |
| Persona fit | With embeddings: `50 * (0.6 * persona_score + 0.4 * sim_norm) * role_confidence`. With local TF-IDF: `30 * persona_score * role_confidence + 20 * local_similarity`. |
| Multi-school reach | `30 * [0, 0.4, 0.75, 1][multi_school_level]` |
| Engagement depth | `20 * (0.6 * repeat + 0.4 * comment_substance)` |

- Embeddings use a contrastive margin: maximum persona cosine minus maximum non-school cosine. `sim_norm = clamp((margin - 0.05) / 0.50, 0, 1)`. Local TF-IDF uses binary term frequencies and computes `local_similarity = max_persona_cosine * (1 - max_non_school_cosine)`. Positive overlap can earn graded similarity points without a recognized role. A run uses one similarity method.
- Score each excerpt by distinct informative words after excluding filler and search-phrase words. Fewer than five informative words earn zero; otherwise the grade is the word count divided by 12, capped at 1. Each post takes its strongest excerpt, and `comment_substance` is the strongest grade across posts. Let `S` be the number of distinct posts with a nonzero grade. `repeat = max(0, S - 1) / (N - 1)` if `N > 1`, else `0`. The same engagement rules apply to all commenters, including unclassified ones. This is a text heuristic; it does not verify relevance or intent. Historical runs without `scoring_version: 2` retain their old repeat and substance calculations when reranked.
- `evidence_level` distinguishes a supported role, partial education-role evidence, insufficient evidence, and a clear non-match to the target role criteria. Older records without a level leave it unknown. Local rules copy an organization from an explicit `at` or `@` headline, or from a pipe-separated segment with an organization cue; they do not infer location.
- Save the unrounded components and round their sum to two decimals. Sort by total descending, then distinct posts descending, then name ascending (PRD §5). Compare names case-insensitively, using exact name and stable identity key for identical sort keys. Assign contiguous ranks starting at 1.
- Use ≥75 for outreach qualification. Dashboard display bands are ≥80, 50 to <80, and <50. The full rank and exports remain available below the threshold.
- A non-`other` classification without a verified source quote is reduced to `other` with zero role confidence, LLM fit, and reach; the scoring formula itself is unchanged. Explanations cite verified text and report the strongest score component and observed post count. They do not turn a classification or non-match reason into a claim about the person. For equal component points, prefer persona fit, then reach, then engagement.
- With `EXPLAIN_WITH_LLM=false` or `local_only`, all wording is deterministic. Otherwise structured output may select a quote for a chat-classified commenter but cannot supply new wording, entities, or numbers. An unsupported selection or unavailable model falls back to the deterministic explanation. The model never controls scores or sort order.
