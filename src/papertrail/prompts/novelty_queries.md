---
id: novelty_queries
version: v2
role: judge
output: NoveltyQueriesDraft
description: Novelty check, step 1 (docs/PROMPTS_V1.md section 7, first prompt). v1 (before the first real run) - 2 to 4 keywords starting with the core subject instead of 2 to 6 (step 05 lesson, scout_queries v2 - arXiv returns only papers whose abstract contains every keyword), general wording instead of the idea's title (step 06 FAQ), the research area shown. v2 (after the first real run, DEVLOG step 06, run 20261203-195706-dev-01-b224) - the length rule comes first as a hard limit with a pattern, because v1 got queries of 10 to 14 keywords for 4 of 6 queries; code also counts the keywords and re-asks once.
---
Give 2 search queries most likely to surface a paper that has already done this idea.
Research area: {area}
Idea: {title}. {one_line}
Method sketch: {method_sketch}
Rules for each query:
- 2 to 4 words in total, in the pattern "<core subject> <task> <method or data>". The search returns only papers whose abstract contains every word, so a fifth word usually means no result at all.
- Start with the core subject of the research area (for example "bitcoin").
- Use general words for the task, the family of methods or the kind of data. Do not copy the idea's title and do not list its features.
- Plain words only: no hyphens, quotes or boolean operators.
Make the two queries different: one about the task and the data, one about the method or the evaluation.
