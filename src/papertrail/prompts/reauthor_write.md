---
id: reauthor_write
version: v2
role: writer
output: ReauthorCandidatesDraft
description: Strategy R (build step 09C, docs/PROMPTS_V1.md section 16c), step 3 of a round - one call per paragraph writes exactly three candidate paragraphs from the claim cards and two human-written example paragraphs. The writer is never shown the earlier wording, on purpose. The text below is copied from docs/build/STEP_09C_rewrite_arm.md part D without changes. avoid_block is empty in round 1; from round 2 it is the line 'An earlier attempt at this paragraph was flagged for the following. Avoid it.' followed by one line per problem (a linter rule with the flagged text, or the reason a guard or the audit rejected the last attempt). Code then runs every deterministic check on each candidate (format, the strict quality guard against the original paragraph, the per-sentence citation checks, exemplar_overlap). v2 (after the first real runs on DEV-01, DEVLOG step 09C, advisor directive S-004) - one sentence added to the hard constraints, that a card with status our_plan is written in the future tense or as a plan, because three of five accepted paragraphs had turned will into the present tense. The asked word range is now 95 to 120 percent of the paragraph (the guard still allows 75 to 130).
---
You are writing one paragraph of a research paper from notes. The notes are claim cards: each card is one thing the paragraph must say. Write the paragraph the way a careful human researcher in this field would write it. You are not shown any earlier wording, and you should not try to guess it.

Section: {section}. This is paragraph {index} of {count} in the section.
The paragraph before it is about: {prev_gist}
The paragraph after it is about: {next_gist}

Claim cards:
{cards}

Two paragraphs written by human researchers follow. They show rhythm and register only.
<example_1>
{exemplar_1}
</example_1>
<example_2>
{exemplar_2}
</example_2>
Take nothing from the examples except how they are written: no facts, terms, names, numbers or citations, and no run of six or more consecutive words.

Hard constraints
- State every card exactly once. Do not leave a card out. Do not add facts, examples, results, numbers or citations that are not on a card.
- Keep each card's certainty and status. "may" stays "may", "suggests" stays "suggests", and planned work stays planned: never describe it as done or as having results. A card with status our_plan is written in the future tense or as a plan ("we will", "we plan to", "we propose to"), never in the present or past tense as if the work were under way.
- Keep every number and unit exactly as written on its card: {numbers}
- Each citation marker on a card goes at the end of the sentence that states that card, right before the sentence's final punctuation, exactly as written. Allowed markers: {cite_markers}. No other marker anywhere.
- Keep these terms unchanged: {protected_terms}
- One paragraph: no lists, no headings, no line breaks. Between {min_words} and {max_words} words.
- No typos, no unusual characters, no first person singular, no question addressed to the reader.

How it should read
- You may merge two cards into one sentence, split one card over two sentences, and change the order of cards where the logic allows it. Do not write one sentence per card in card order.
- Vary sentence length and sentence openings the way the examples do. Do not start two sentences in a row with the same word.
- Say things plainly. No scene-setting opener about a fast-moving field. No "It is important to note". No "Furthermore", "Moreover" or "Additionally" at the start of a sentence. No stacked hedges such as "may potentially suggest". No promotional adjectives. No list of three unless the cards contain exactly those three things.
{avoid_block}

Return three candidate paragraphs. They must differ from each other in sentence boundaries, and in the order of the cards where the order is free.
