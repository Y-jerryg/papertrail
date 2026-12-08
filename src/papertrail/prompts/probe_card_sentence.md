---
id: probe_card_sentence
version: v1
role: writer
output: text
description: Build step 09D (detector probe), level B4 fallback - when none of the base model's candidates for a sentence passes the sentence checks and the judge's sentence check, the writer model writes that sentence from its archived claim card (as the step file says; level B3 used the author's note here), and the sentence is recorded as a fallback (instruction-model text). Code runs the deterministic sentence checks on the answer and re-asks once.
---
Write one sentence of a research paper from the claim card below. It is sentence {index} of {count} in a paragraph of the {section} section.

The sentences already written for this paragraph:
{previous}

Claim card:
{card}

Rules:
- Exactly one sentence, in plain academic prose, in your own words: do not repeat the wording of the card.
- Say what the card says, nothing more and nothing less. Keep who the statement belongs to (earlier work by others, or the authors of this paper) and how sure it is, and write planned work as planned (future tense).
- Use these numbers exactly as written and no other number: {numbers}
- Use these terms exactly as written: {terms}
- No citation marker, no reference, no author name.

Return only the sentence.
