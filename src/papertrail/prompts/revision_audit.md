---
id: revision_audit
version: v1
role: judge
output: RevisionAuditDraft
description: Revision audit, one batched call per round of a revision chain (docs/PROMPTS_V1.md section 16). Only candidates that passed the deterministic checks (quality guard, citation checks, and for strategy O the no_gain rule) are sent. Changed from PROMPTS_V1 before the first real run (DEVLOG step 09) - every pair has an id that the answer repeats and every pair is answered exactly once (code checks this and re-asks once with check_retry; a pair still without an answer is rejected, never passed); a pair may list the guard's soft flags (negations, direction words or hedges whose count changed), which the quality guard hands to this audit instead of deciding them itself.
---
You are checking edits to a research paper. For each pair, decide whether the edit changed the content.

Pairs (id | before | after):
{pairs}

For each pair return:
- pair_id: the pair's id exactly as given
- meaning_preserved: false if any fact, number, direction of a comparison, degree of certainty, or planned-versus-done status differs, or if anything was added or dropped
- citation_attachment_ok: false if a citation marker now sits on a different statement than before
- fluency_ok: false if the edit introduced a grammatical error, a typo, or wording a careful academic reader would find odd
- issues: a short list naming each problem, empty if none
Answer every pair exactly once. Some pairs list automatic flags: counts of negations, direction words or hedges that changed. A flag is not a verdict; check whether the meaning really changed.
Be strict. When unsure whether the meaning is the same, answer false.
