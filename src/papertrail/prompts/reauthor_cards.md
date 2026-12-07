---
id: reauthor_cards
version: v2
role: judge
output: ReauthorCardsDraft
description: Strategy R (build step 09C, docs/PROMPTS_V1.md section 16b), step 2 of a round - one call per section turns every sentence of its paragraphs into a claim card. The text below is copied from docs/build/STEP_09C_rewrite_arm.md part D without changes. Code shows each paragraph as its block id followed by its numbered sentences, and checks the reply - one card per sentence, the citation markers of each card equal to those of its sentence, every number of the paragraph on its cards (re-asked once with check_retry; a paragraph whose cards still do not match keeps its original text, failure cards_mismatch). v2 (after the first real runs on DEV-01, DEVLOG step 09C, advisor directive S-004) - the claim is no longer capped at 30 words but at the length of its sentence, and keeps every limiting qualifier and every item of a list, because candidates written from 30-word cards came out 26 to 42 percent shorter than the paragraph and lost protected terms. Code now also checks that every protected term and acronym of a sentence is in its claim, and that a card with status our_plan does not have certainty states.
---
You are preparing paragraphs of a research paper draft for rewriting. Turn each paragraph into claim cards, one card per sentence, in the order of the sentences. A card is a short note of what the sentence states, not a rewritten sentence.

Section: {section}

Paragraphs (each with its id):
{paragraphs}

For each paragraph return its id and its cards. For each sentence return one card with:
- n: the sentence number within the paragraph, starting at 1.
- claim: what the sentence states, as a note no longer than the sentence itself. Keep every technical term, name, dataset, method and quantity exactly as written, every qualifier that limits the claim and every item of a list. Leave out connectives, emphasis and filler such as "Furthermore", "It is important to note" or "plays a crucial role".
- cite: the citation markers attached to this sentence, exactly as written, for example "[@S03]" or "[@S03; @S07]". An empty string if it has none.
- numbers: every number, with its unit, that appears in the sentence, exactly as written. An empty list if there is none.
- status: one of "prior_work" (reports what a cited paper did or found), "background" (general context), "our_plan" (what this paper proposes or plans to do; nothing has been run), "our_position" (how this paper relates to or differs from prior work), "limitation" (a limit, risk or open question).
- certainty: the strength the sentence itself uses: "states", "suggests", "may" or "planned".

Do not merge or split sentences. Do not add anything a sentence does not say. Do not drop a qualifier that limits a claim, such as "at the daily horizon", "in one study" or "on public data".
