---
id: revision_audit_h
version: v3
role: judge
output: HumanizerAuditDraft
description: Revision audit of one section rewritten by the strategy-H agent (build step 09B), one call per section after the quality guard in additive mode and the support audit have passed. The H reading of docs/PROMPTS_V1.md section 16 (D-068) - the rewrite may add cited sentences, so "something was added" is no longer a failure by itself; existing claims must not change or disappear, a new factual sentence without a citation fails, added content must be about its paragraph's point (step 09B FAQ), and the register must stay academic (fluency_ok, step 09B FAQ). The guard's soft flags are shown as hints, not verdicts. v2 after the first trial chain (H-trial1 on DEV-01) - in all four sections that reached this audit nothing had been added, yet new_facts_cited and new_content_relevant came back false with an empty issues list; the two checks now say that they hold when nothing was added, and every false answer must be named in issues. v3 after the second trial chain (H-trial2) - the same false answers with empty issues came back, so the two checks are renamed for what true means, no_uncited_new_facts and no_off_topic_additions (the schema field names were read as questions such as "were new facts cited?"), and the schema carries a description per field.
---
You are checking a revision of one section of a research paper. The reviser was allowed to reword the section and to add a few sentences that state facts from the cited papers, each with a citation marker such as [@S03]. It was not allowed to change or drop anything the original says.

Section: {section}

Original:
"""{before}"""

Revision:
"""{after}"""

Sentences of the revision that code found to carry new content (other sentences may have been reworded):
{new_sentences}
{flags}

Return:
- claims_preserved: false if any claim of the original is missing from the revision or now says something different: a fact, a number, the direction of a comparison, the degree of certainty, or planned-versus-done status. Rewording, merging or splitting sentences is fine when every claim stays the same.
- citation_attachment_ok: false if a citation marker of the original now sits on a statement it did not support before.
- no_uncited_new_facts: false if the revision adds a sentence that states a fact about prior work, data, numbers or results without a citation marker. A sentence that only connects or frames what the section already says needs no citation. True otherwise, also when the revision adds nothing.
- no_off_topic_additions: false if content that the revision adds is not about the point of the paragraph it was added to. True otherwise, also when the revision adds nothing.
- fluency_ok: false if the revision has a grammatical error, a typo, or wording a careful academic reader would find odd, including first-person singular, a question addressed to the reader, a conversational aside, humour or a personal opinion.
- issues: one entry for each false answer, naming the problem behind it; empty if every answer is true.
Be strict: when you are unsure whether a claim or a citation changed, answer false and name the doubt in issues.
