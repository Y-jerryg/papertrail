---
id: probe_sentence
version: v1
role: writer
output: text
description: Build step 09D (detector probe), level B3 fallback - when none of the base model's candidates for one sentence passes the sentence checks, the writer model writes that sentence from the author's note, and the sentence is recorded as a fallback (it is instruction-model text, not base-model text). Code runs the same sentence checks on the answer (one sentence, the numbers and terms of the note, no other number, planned work written as planned, no reference of its own) and re-asks once.
---
Write one sentence of a research paper from the author's note below. It is sentence {index} of {count} in a paragraph of the {section} section.

The sentences already written for this paragraph:
{previous}

Note for the sentence to write:
{note}

Rules:
- Exactly one sentence, in plain academic prose.
- Say what the note says, nothing more and nothing less. Keep how sure the note is, and write planned work as planned (future tense).
- Use these numbers exactly as written and no other number: {numbers}
- Use these terms exactly as written: {terms}
- No citation marker, no reference, no author name.

Return only the sentence.
