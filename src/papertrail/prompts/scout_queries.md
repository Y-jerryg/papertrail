---
id: scout_queries
version: v2
role: judge
output: ScoutQueriesDraft
description: Scripted scout, step 1 (docs/PROMPTS_V1.md section 2). v2 (after the first real run, DEVLOG step 05) - 2 to 4 keywords starting with the core subject, because arXiv finds only papers whose abstract contains every keyword; v1 asked for 2 to 6 keywords and its 6-7-keyword queries found 0-3 papers each. Both versions also require the core subject in every query (step 05 FAQ).
---
Propose search queries for finding papers on the brief below.
Research area: {area}
User's idea (may be empty): {given_idea}
Return 4 to 6 queries. Each query is 2 to 4 plain keywords without hyphens, quotes or boolean operators, and starts with the core subject of the area (for example "bitcoin"), so that the results stay on topic. Keep queries short: arXiv returns only papers whose abstract contains every keyword. Cover: the core task, one or two method families, data or benchmarks, and evaluation or critique of the area. For each query say whether it should go to "s2" or "arxiv".
