---
id: scout_rank
version: v2
role: judge
output: PaperSelectionDraft
description: Scripted scout, step 2 (docs/PROMPTS_V1.md section 3). Each choice is labelled with its kind so that code can check the composition rule (DECISIONS D-045). v2 (after the first real run, DEVLOG step 05) - says what "on topic" means; v1 filled the minimum with papers on stocks and FX rates from a venue-filtered search.
---
Select between {min_sources} and {max_sources} papers for the brief from the candidates below.
Research area: {area}
User's idea (may be empty): {given_idea}
Candidates (id | year | venue | citations | title | abstract excerpt):
{candidates}
Choose papers that are clearly on topic and whose abstract states a concrete method, dataset or finding. On topic means the paper studies the subject of the research area itself; a paper about another asset, market or domain is off topic, and so is a general method whose abstract does not apply it to this subject. Include at least one survey or critical evaluation paper and at least three method papers if the candidates allow. Use only ids from the list. Give a one-sentence reason for each choice and its kind: method, survey, evaluation, dataset or other.
