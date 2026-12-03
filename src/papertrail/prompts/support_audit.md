---
id: support_audit
version: v1
role: judge
output: SupportAuditDraft
description: verify node, support audit of cited sentences in batches of at most 8 (docs/PROMPTS_V1.md section 11). Additions made before the first real run (DEVLOG step 07) - every item has an id that the answer repeats (code checks that each item is answered exactly once, re-asked once with check_retry); a sentence that also describes the proposed work is judged only on what it says about the cited sources (positioning sentences such as "unlike S08, which ..., we will ..." would otherwise always look unsupported).
---
Check whether each sentence is supported by the evidence from the sources it cites.

For each item you get: the sentence, and the evidence (quote and paraphrase) from each cited source.
Items:
{items}

For each item return:
- item_id: the item's id exactly as given
- verdict: "supported" (the evidence says this), "partial" (the evidence says something weaker or narrower), "unsupported" (the evidence does not say this), "contradicted" (the evidence says the opposite)
- reason: one sentence pointing to the exact words that decide it
Answer every item exactly once. Judge only from the evidence shown. General knowledge does not count as support. A number counts as supported only if it appears in the evidence. When a sentence also describes the work proposed in this paper, judge only what it says about the cited sources.
