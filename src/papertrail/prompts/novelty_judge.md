---
id: novelty_judge
version: v2
role: judge
output: NoveltyJudgeDraft
description: Novelty check, step 2 (docs/PROMPTS_V1.md section 7, second prompt). v1 (before the first real run) - closest_prior must use keys "from the list above". v2 (after the first real run, DEVLOG step 06, run 20261203-195706-dev-01-b224) - "likely_already_done" is defined by the research question, not by a shared task, data or model family, and the score says that an idea likely already done is hard to defend; v1 judged an idea about regime stability likely_already_done because a paper used the same data and models, gave it 4/5 and named the difference in its own rationale (step 06 FAQ, a different work judged already done). Code checks that every key was shown and that the status and the score agree (re-asked once with check_retry).
---
Decide how close existing papers are to a proposed idea. Judge only from the abstracts shown.

Idea: {title}. {one_line}
Method sketch: {method_sketch}
Candidate prior work (key | year | title | abstract):
{candidates}

Return:
- status: "likely_already_done" if a listed paper already answers essentially the same question as the idea's claim, on the same kind of data; using the same task, data or model family is not enough. "related_work_exists" if listed papers overlap in part. "no_close_match_found" if nothing listed is close. The last value is not proof of novelty.
- closest_prior: up to 3 keys from the list above, closest first
- rationale: 2 to 4 sentences naming the specific overlap and the specific difference
- score: 1 to 5 for how defensible the idea is given this prior work; an idea that is likely already done is hard to defend
If an abstract is missing, say so instead of guessing what the paper does.
