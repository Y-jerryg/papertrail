---
id: reauthor_audit
version: v2
role: judge
output: ReauthorAuditDraft
description: Strategy R (build step 09C, docs/PROMPTS_V1.md section 16d), step 6 of a round - one batched call per section audits the best-ranked candidate of each paragraph against the original paragraph and its claim cards; paragraphs whose candidate fails get their second-ranked candidate audited in a second call (at most two audits per paragraph). Any of the five answers false rejects the candidate; an item without an answer after one re-ask (check_retry) is rejected, never passed. The text below was copied from docs/build/STEP_09C_rewrite_arm.md part D. v2 (after the first real runs on DEV-01, DEVLOG step 09C, advisor directive S-004) - certainty_preserved now tells the auditor to check tense and modality sentence by sentence, because v1 answered true for rewrites that turned we will compare into are compared and will summarize into is shown.
---
You are checking rewritten paragraphs of a research paper against the original paragraphs and their claim cards. The rewriter was allowed to change wording, sentence boundaries and the order of statements. It was not allowed to change what a paragraph says.

Section: {section}

{items}

Each item has an id, the original paragraph, its claim cards and the rewrite. For each item return:
- id
- claims_present: false if any card's claim is missing from the rewrite or now says something different: a fact, a number, the direction of a comparison, or a limiting qualifier.
- certainty_preserved: false if the rewrite states anything more strongly or more weakly than the original does, or describes planned work as done or as having results. Check tense and modality sentence by sentence: where the original says "will", "plan to" or "propose", the rewrite must still present that work as planned; a present-tense or past-tense description of it (for example "are compared", "takes", "is shown") is false.
- no_new_content: false if the rewrite states a fact, example, result, number or citation that is not in the original.
- citation_attachment_ok: false if a citation marker now sits on a statement that it did not support in the original.
- fluency_ok: false if the rewrite has a grammatical error, a typo, or wording a careful academic reader would find odd.
- issues: one entry for each false answer, naming the problem and the card numbers concerned; empty if every answer is true.

Rewording, merging, splitting and reordering are fine when every claim stays the same. Be strict: when you are unsure whether a claim or a citation changed, answer false and name the doubt in issues.
